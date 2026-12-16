import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import {
  addStudySession,
  confirmCandidateSession,
  dismissCandidateSession,
  getCandidateSessions,
  getStudySessions,
  listSyllabuses,
  logStudyEvent,
} from '../api';

const TRACKED_ROUTES = ['/quiz-setup', '/quiz', '/dashboard'];
const IDLE_TIMEOUT_MS = 2 * 60 * 1000; // 2 minutes
const PING_INTERVAL_MS = 60 * 1000; // 60 seconds active time per ping
const STUDY_CHECKIN_THRESHOLD_SEC = 3 * 60; // 3 minutes of active usage

export default function StudyActivityTracker() {
  const { isAuthenticated } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  const [candidates, setCandidates] = useState([]);
  const [minimized, setMinimized] = useState(false);
  const [editSubject, setEditSubject] = useState('');
  const [editDuration, setEditDuration] = useState('');
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState('');

  // Centered study check-in modal state: null | 'initial' | 'log' | 'continue' | 'continue_log'
  const [checkinModal, setCheckinModal] = useState(null);
  const [checkinSubject, setCheckinSubject] = useState('');
  const [checkinDuration, setCheckinDuration] = useState('25');
  const [lastLoggedDuration, setLastLoggedDuration] = useState(25);
  const [subjectOptions, setSubjectOptions] = useState([]);

  const lastInteractionRef = useRef(Date.now());
  const activeSecondsRef = useRef(0);
  const totalActiveSecondsRef = useRef(0);
  const checkinPromptedRef = useRef(false);
  const continueTimerRef = useRef(null);
  const activeStudySessionRef = useRef(null);
  const routeRef = useRef(location.pathname);
  const stateRef = useRef(location.state);

  routeRef.current = location.pathname;
  stateRef.current = location.state;

  const fetchCandidates = useCallback(async () => {
    if (!isAuthenticated) return;
    try {
      const res = await getCandidateSessions();
      const list = res.data?.candidate_sessions || res.data?.sessions || res.data?.items || [];
      const pending = Array.isArray(list) ? list.filter((c) => !c.status || c.status === 'pending') : [];
      setCandidates(pending);
    } catch {
      // Silently ignore background polling errors
    }
  }, [isAuthenticated]);

  const activeCandidate = candidates[0] || null;
  const activeCandidateId = activeCandidate?.id ?? null;
  const activeCandidateSubject = activeCandidate?.subject || '';
  const activeCandidateDuration = Math.max(
    1,
    Math.round(activeCandidate?.active_duration_min || activeCandidate?.duration_min || 15)
  );

  useEffect(() => {
    if (activeCandidateId != null) {
      setEditSubject(activeCandidateSubject);
      setEditDuration(String(activeCandidateDuration));
    }
  }, [activeCandidateId, activeCandidateSubject, activeCandidateDuration]);

  useEffect(() => {
    if (!isAuthenticated) {
      setCandidates([]);
      sessionStorage.removeItem('cognisync_checkin_prompted');
      return;
    }
    if (!sessionStorage.getItem('cognisync_checkin_prompted')) {
      sessionStorage.setItem('cognisync_checkin_prompted', '1');
      checkinPromptedRef.current = true;
      const st = stateRef.current || {};
      setCheckinSubject(st.subject || st.studySession?.subject || '');
      setCheckinDuration('25');
      setCheckinModal('initial');
    }
    Promise.all([
      listSyllabuses().catch(() => ({ data: {} })),
      getStudySessions().catch(() => ({ data: {} })),
    ]).then(([docRes, sessRes]) => {
      const docSubjects = (docRes.data?.syllabuses || []).map((d) => d.subject).filter(Boolean);
      const sessSubjects = (sessRes.data?.sessions || []).map((s) => s.subject).filter((s) => s && s !== 'Sleep & Fatigue Check-in');
      setSubjectOptions([...new Set([...docSubjects, ...sessSubjects])]);
    });
    fetchCandidates();
    const handleRefresh = () => fetchCandidates();
    window.addEventListener('cognisync:refresh-candidates', handleRefresh);
    return () => window.removeEventListener('cognisync:refresh-candidates', handleRefresh);
  }, [isAuthenticated, location.pathname, fetchCandidates]);

  useEffect(() => {
    if (!isAuthenticated) return;

    const markActive = () => {
      lastInteractionRef.current = Date.now();
    };

    const events = ['mousemove', 'mousedown', 'keydown', 'scroll', 'touchstart'];
    events.forEach((ev) => window.addEventListener(ev, markActive, { passive: true }));

    const sendPing = async (seconds) => {
      const route = routeRef.current;
      if (!TRACKED_ROUTES.includes(route) || seconds < 10) return;
      const st = stateRef.current || {};
      try {
        await logStudyEvent({
          event_type: 'study_ping',
          subject: st.subject || st.studySession?.subject || null,
          topic: st.topic || st.studySession?.topic || null,
          metadata: {
            route,
            active_seconds: seconds,
          },
        });
        fetchCandidates();
      } catch {
        // Non-intrusive background ping; ignore transient errors
      }
    };

    const tick = setInterval(() => {
      const isTracked = TRACKED_ROUTES.includes(routeRef.current);
      const isVisible = document.visibilityState === 'visible';
      const isAwake = Date.now() - lastInteractionRef.current < IDLE_TIMEOUT_MS;

      if (isVisible && isAwake) {
        totalActiveSecondsRef.current += 5;
        if (!checkinPromptedRef.current && totalActiveSecondsRef.current >= STUDY_CHECKIN_THRESHOLD_SEC) {
          checkinPromptedRef.current = true;
          const st = stateRef.current || {};
          setCheckinSubject(st.subject || st.studySession?.subject || '');
          setCheckinDuration('25');
          setCheckinModal('initial');
        }
      }

      if (isTracked && isVisible && isAwake) {
        activeSecondsRef.current += 5;
        if (activeSecondsRef.current * 1000 >= PING_INTERVAL_MS) {
          const toSend = activeSecondsRef.current;
          activeSecondsRef.current = 0;
          sendPing(toSend);
        }
      }
    }, 5000);

    return () => {
      clearInterval(tick);
      if (continueTimerRef.current) clearTimeout(continueTimerRef.current);
      events.forEach((ev) => window.removeEventListener(ev, markActive));
    };
  }, [isAuthenticated, fetchCandidates]);

  const handleConfirm = async () => {
    if (!activeCandidate) return;
    setBusy(true);
    setFeedback('');
    try {
      await confirmCandidateSession(activeCandidate.id, {
        subject: editSubject.trim() || activeCandidate.subject || 'General Study',
        duration_min: Math.max(1, Math.min(600, Number(editDuration) || 15)),
      });
      setCandidates((prev) => prev.filter((c) => c.id !== activeCandidate.id));
      setFeedback('Study session logged.');
      window.dispatchEvent(new Event('cognisync:refresh-candidates'));
      setTimeout(() => setFeedback(''), 3000);
    } catch {
      setFeedback('Could not confirm session. Try from Study Log.');
    } finally {
      setBusy(false);
    }
  };

  const handleDismiss = async () => {
    if (!activeCandidate) return;
    setBusy(true);
    setFeedback('');
    try {
      await dismissCandidateSession(activeCandidate.id);
      setCandidates((prev) => prev.filter((c) => c.id !== activeCandidate.id));
      window.dispatchEvent(new Event('cognisync:refresh-candidates'));
    } catch {
      setFeedback('Could not dismiss session.');
    } finally {
      setBusy(false);
    }
  };

  const scheduleContinuationPrompt = (minutes, subjectName) => {
    if (continueTimerRef.current) clearTimeout(continueTimerRef.current);
    continueTimerRef.current = setTimeout(() => {
      setLastLoggedDuration(minutes);
      setCheckinSubject(subjectName);
      setCheckinDuration(String(minutes));
      setCheckinModal('continue');
    }, minutes * 60 * 1000);
  };

  const handleDeclineCheckin = async () => {
    const isContinue = checkinModal === 'continue';
    setCheckinModal(null);
    try {
      await logStudyEvent({
        event_type: isContinue ? 'study_continuation_declined' : 'study_check_declined',
        subject: checkinSubject.trim() || null,
        metadata: { active_seconds: totalActiveSecondsRef.current },
      });
    } catch {
      // Ignore background logging errors
    }
  };

  const handleLogCheckin = async () => {
    const durationMin = Math.max(1, Math.min(600, Number(checkinDuration) || 25));
    const subjectName = checkinSubject.trim() || 'General Study';
    const isContinue = checkinModal === 'continue_log';
    setBusy(true);
    try {
      const res = await addStudySession({
        subject: subjectName,
        topic: isContinue ? 'Continued study block' : 'Active study session',
        duration_min: durationMin,
      });
      const createdSession = res.data?.session || res.data || {};
      activeStudySessionRef.current = {
        id: createdSession.session_id || createdSession.id || null,
        subject: subjectName,
        topic: createdSession.topic || (isContinue ? 'Continued study block' : 'Active study session'),
        duration_min: durationMin,
      };
      try {
        await logStudyEvent({
          event_type: isContinue ? 'study_continuation_confirmed' : 'study_check_confirmed',
          subject: subjectName,
          metadata: { duration_min: durationMin },
        });
      } catch {
        // Non-blocking event log
      }
      setCheckinModal(null);
      setFeedback(`Logged ${durationMin} min for ${subjectName}.`);
      setTimeout(() => setFeedback(''), 3500);
      scheduleContinuationPrompt(durationMin, subjectName);
    } catch {
      setFeedback('Could not log study session.');
    } finally {
      setBusy(false);
    }
  };

  const handleTakeQuizNow = () => {
    const sess = activeStudySessionRef.current;
    setCheckinModal(null);
    navigate('/quiz-setup', {
      state: {
        subject: sess?.subject || checkinSubject.trim() || '',
        studySessionId: sess?.id || null,
        studySession: sess || null,
      },
    });
  };

  if (!isAuthenticated) return null;

  const modalOverlay = checkinModal && (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Study session check-in"
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 1000,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '1.5rem',
        background: 'rgba(10, 12, 9, 0.72)',
        backdropFilter: 'blur(10px)',
        WebkitBackdropFilter: 'blur(10px)',
      }}
    >
      <div
        className="glass-panel"
        style={{
          maxWidth: 460,
          width: '100%',
          borderRadius: 'var(--radius-2xl)',
          padding: '2rem',
          display: 'grid',
          gap: '1.1rem',
          border: '1px solid rgba(201, 214, 155, 0.25)',
        }}
      >
        <p className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>
          {checkinModal === 'continue' || checkinModal === 'continue_log'
            ? 'STUDY BLOCK COMPLETE'
            : 'STUDY CHECK-IN'}
        </p>

        {checkinModal === 'initial' && (
          <>
            <h2 className="newsreader" style={{ fontSize: '1.5rem', margin: 0 }}>
              Are you studying or planning to study now?
            </h2>
            <p style={{ color: 'var(--on-surface-variant)', fontSize: '0.9rem', margin: 0 }}>
              You&apos;ve been active for a few minutes. Let us know so we can log your study time accurately.
            </p>
            <div style={{ display: 'flex', gap: '0.75rem', marginTop: '0.25rem' }}>
              <button type="button" className="glow-button" style={{ flex: 1 }} onClick={() => setCheckinModal('log')}>
                Yes, log study time
              </button>
              <button type="button" className="secondary-button" style={{ flex: 1 }} onClick={handleDeclineCheckin}>
                No, just browsing
              </button>
            </div>
          </>
        )}

        {(checkinModal === 'log' || checkinModal === 'continue_log') && (
          <>
            <h2 className="newsreader" style={{ fontSize: '1.45rem', margin: 0 }}>
              {checkinModal === 'continue_log' ? 'How many more minutes?' : 'Log your study block'}
            </h2>
            <div style={{ display: 'grid', gap: '0.75rem' }}>
              <div>
                <label className="label-sm">Subject</label>
                <input
                  className="ghost-input"
                  list="checkin-subject-options"
                  value={checkinSubject}
                  onChange={(e) => setCheckinSubject(e.target.value)}
                  placeholder="Select or type a subject (e.g. Algorithms)"
                />
                <datalist id="checkin-subject-options">
                  {subjectOptions.map((s) => (
                    <option key={s} value={s} />
                  ))}
                </datalist>
              </div>
              <div>
                <label className="label-sm">Duration (minutes)</label>
                <input
                  type="number"
                  min="1"
                  max="600"
                  className="ghost-input"
                  value={checkinDuration}
                  onChange={(e) => setCheckinDuration(e.target.value)}
                />
              </div>
            </div>
            <div style={{ display: 'flex', gap: '0.75rem', marginTop: '0.25rem' }}>
              <button type="button" className="glow-button" style={{ flex: 1 }} onClick={handleLogCheckin} disabled={busy}>
                {busy ? 'Logging…' : 'Log & Start Timer'}
              </button>
              <button type="button" className="secondary-button" onClick={handleDeclineCheckin} disabled={busy}>
                Cancel
              </button>
            </div>
            <small style={{ color: 'var(--text-muted)' }}>
              Saved directly to your Study Log. When the timer ends, you can continue or take a linked quiz.
            </small>
          </>
        )}

        {checkinModal === 'continue' && (
          <>
            <h2 className="newsreader" style={{ fontSize: '1.5rem', margin: 0 }}>
              Your {lastLoggedDuration} min block is up. Are you going to continue?
            </h2>
            <p style={{ color: 'var(--on-surface-variant)', fontSize: '0.9rem', margin: 0 }}>
              Continue studying, take a quiz linked to this session, or finish for now.
            </p>
            <div style={{ display: 'flex', gap: '0.75rem', marginTop: '0.25rem', flexWrap: 'wrap' }}>
              <button type="button" className="glow-button" style={{ flex: 1 }} onClick={handleTakeQuizNow}>
                Take a quiz now
              </button>
              <button type="button" className="secondary-button" style={{ flex: 1 }} onClick={() => setCheckinModal('continue_log')}>
                Yes, continue
              </button>
              <button type="button" className="secondary-button" style={{ flex: 1 }} onClick={handleDeclineCheckin}>
                No, I&apos;m done
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );

  return (
    <>
      {modalOverlay}
      {feedback && (
        <div className="activity-tracker-pill" role="status">
          <span>{feedback}</span>
        </div>
      )}
    </>
  );
}

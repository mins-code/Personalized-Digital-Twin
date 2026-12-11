import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import {
  confirmCandidateSession,
  dismissCandidateSession,
  getCandidateSessions,
  logStudyEvent,
} from '../api';

const TRACKED_ROUTES = ['/quiz-setup', '/quiz', '/dashboard'];
const IDLE_TIMEOUT_MS = 2 * 60 * 1000; // 2 minutes
const PING_INTERVAL_MS = 60 * 1000; // 60 seconds active time per ping

export default function StudyActivityTracker() {
  const { isAuthenticated } = useAuth();
  const location = useLocation();

  const [candidates, setCandidates] = useState([]);
  const [minimized, setMinimized] = useState(false);
  const [editSubject, setEditSubject] = useState('');
  const [editDuration, setEditDuration] = useState('');
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState('');

  const lastInteractionRef = useRef(Date.now());
  const activeSecondsRef = useRef(0);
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
      return;
    }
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

  if (!isAuthenticated) return null;

  if (!activeCandidate) {
    if (!feedback) return null;
    return (
      <div className="activity-tracker-pill" role="status">
        <span>{feedback}</span>
      </div>
    );
  }

  if (minimized) {
    return (
      <button
        type="button"
        className="activity-tracker-pill"
        onClick={() => setMinimized(false)}
      >
        <span className="material-symbols-outlined" style={{ fontSize: '1rem' }}>schedule</span>
        <span>{candidates.length} detected study {candidates.length === 1 ? 'session' : 'sessions'}</span>
      </button>
    );
  }

  return (
    <aside className="activity-tracker-bar" role="region" aria-label="Detected study session">
      <div style={{ flex: '1 1 240px', minWidth: 0 }}>
        <p className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>
          IN-APP STUDY SESSION DETECTED {candidates.length > 1 ? `(${candidates.length} PENDING)` : ''}
        </p>
        <p className="text-xs text-on-surface-variant" style={{ marginTop: '0.2rem' }}>
          Review and confirm to add to your study log, or dismiss.
        </p>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
        <input
          aria-label="Detected session subject"
          className="ghost-input"
          style={{ width: '150px', minHeight: '36px', padding: '0.4rem 0.65rem', fontSize: '0.84rem' }}
          value={editSubject}
          onChange={(e) => setEditSubject(e.target.value)}
          placeholder="Subject"
        />
        <input
          aria-label="Detected session duration minutes"
          type="number"
          min="1"
          max="600"
          className="ghost-input"
          style={{ width: '82px', minHeight: '36px', padding: '0.4rem 0.65rem', fontSize: '0.84rem' }}
          value={editDuration}
          onChange={(e) => setEditDuration(e.target.value)}
        />
        <span className="text-xs text-on-surface-variant">min</span>
        <button
          type="button"
          className="glow-button"
          style={{ minHeight: '36px', padding: '0.4rem 0.85rem', fontSize: '0.8rem' }}
          onClick={handleConfirm}
          disabled={busy}
        >
          Confirm
        </button>
        <button
          type="button"
          className="secondary-button"
          style={{ minHeight: '36px', padding: '0.4rem 0.75rem', fontSize: '0.8rem' }}
          onClick={handleDismiss}
          disabled={busy}
        >
          Dismiss
        </button>
        <button
          type="button"
          className="secondary-button"
          style={{ minHeight: '36px', padding: '0.4rem 0.6rem', fontSize: '0.8rem' }}
          onClick={() => setMinimized(true)}
          title="Minimize"
          aria-label="Minimize activity bar"
        >
          –
        </button>
      </div>
      {feedback && <p className="text-xs text-secondary-fixed" style={{ width: '100%' }}>{feedback}</p>}
    </aside>
  );
}

import { useState, useEffect, useCallback } from 'react';
import { Link } from 'react-router-dom';
import {
  addStudySession,
  getStudySessions,
  getDashboardMeta,
  listSyllabuses,
  getCandidateSessions,
  confirmCandidateSession,
  dismissCandidateSession,
} from '../api';
import NoiseOverlay from '../components/NoiseOverlay';

export default function StudyLogPage() {
  const [form, setForm] = useState({
    subject: '',
    duration_min: '',
    sleep_hours: '',
    sleep_efficiency_pct: '',
    sleep_fragmentation_index: '',
    sleep_onset_latency_min: '',
    total_steps: '',
    active_minutes: '',
    mvpa_minutes: '',
    sedentary_minutes: '',
    fatigue_label_code: '',
  });
  const [meta, setMeta]       = useState(null);
  const [sessions, setSessions] = useState([]);
  const [candidates, setCandidates] = useState([]);
  const [candidateEdits, setCandidateEdits] = useState({});
  const [candidateBusyId, setCandidateBusyId] = useState(null);
  const [msg, setMsg]         = useState({ type: '', text: '' });
  const [loading, setLoading] = useState(false);
  const [subjects, setSubjects] = useState([]);
  const [savedSessionId, setSavedSessionId] = useState(null);
  const [selectedSession, setSelectedSession] = useState(null);

  const loadCandidates = useCallback(() => {
    return getCandidateSessions()
      .then(res => {
        const rows = res.data?.candidates || res.data?.candidate_sessions || res.data?.sessions || [];
        setCandidates(rows);
      })
      .catch(() => setCandidates([]));
  }, []);

  useEffect(() => {
    getDashboardMeta().then(res => setMeta(res.data)).catch(() => {});
    getStudySessions().then(res => setSessions(res.data.sessions || [])).catch(() => {});
    loadCandidates();
    listSyllabuses().then(res => {
      const available = [...new Set((res.data.syllabuses || []).map(f => f.subject).filter(subject => subject && subject !== 'Unclassified'))];
      setSubjects(available);
    }).catch(() => {});
  }, [loadCandidates]);

  useEffect(() => {
    if (!selectedSession) return undefined;
    const closeOnEscape = event => { if (event.key === 'Escape') setSelectedSession(null); };
    document.addEventListener('keydown', closeOnEscape);
    return () => document.removeEventListener('keydown', closeOnEscape);
  }, [selectedSession]);

  const handleChange = e => {
    setSavedSessionId(null);
    setForm(current => ({ ...current, [e.target.name]: e.target.value }));
  };

  const handleCandidateEdit = (id, field, value) => {
    setCandidateEdits(prev => ({
      ...prev,
      [id]: { ...(prev[id] || {}), [field]: value },
    }));
  };

  const handleConfirmCandidate = async (candidate) => {
    const edits = candidateEdits[candidate.id] || {};
    const subject = (edits.subject ?? candidate.subject ?? '').trim();
    const durationMin = Number(edits.duration_min ?? candidate.active_duration_min ?? candidate.duration_min ?? 15);
    if (!subject) {
      setMsg({ type: 'error', text: 'Enter a subject name before confirming this captured session.' });
      return;
    }
    setCandidateBusyId(candidate.id);
    setMsg({ type: '', text: '' });
    try {
      const payload = {
        subject,
        topic: edits.topic ?? candidate.topic ?? '',
        duration_min: Math.max(1, Math.min(600, Math.round(durationMin))),
      };
      if (edits.sleep_hours !== undefined && edits.sleep_hours !== '') {
        payload.sleep_hours = Number(edits.sleep_hours);
      }
      await confirmCandidateSession(candidate.id, payload);
      setMsg({ type: 'success', text: `Confirmed auto-captured session for ${subject} (${payload.duration_min} min).` });
      await Promise.all([
        loadCandidates(),
        getStudySessions().then(res => setSessions(res.data.sessions || [])).catch(() => {}),
        getDashboardMeta().then(res => setMeta(res.data)).catch(() => {}),
      ]);
    } catch (err) {
      setMsg({ type: 'error', text: err?.response?.data?.error || 'Could not confirm candidate session.' });
    } finally {
      setCandidateBusyId(null);
    }
  };

  const handleDismissCandidate = async (candidateId) => {
    setCandidateBusyId(candidateId);
    setMsg({ type: '', text: '' });
    try {
      await dismissCandidateSession(candidateId);
      setCandidates(prev => prev.filter(item => item.id !== candidateId));
      setMsg({ type: 'success', text: 'Dismissed auto-captured session.' });
    } catch (err) {
      setMsg({ type: 'error', text: err?.response?.data?.error || 'Could not dismiss candidate session.' });
    } finally {
      setCandidateBusyId(null);
    }
  };

  const handleSaveFatigueOnly = async () => {
    setMsg({ type: '', text: '' });
    setLoading(true);
    try {
      const saved = await addStudySession({
        ...form,
        subject: form.subject.trim() || 'Sleep & Fatigue Check-in',
        duration_min: Number(form.duration_min) || 1,
      });
      setSavedSessionId(saved.data.session_id);
      setMsg({ type: 'success', text: 'Sleep & fatigue data saved.' });
      const res = await getStudySessions();
      setSessions(res.data.sessions || []);
      getDashboardMeta().then(metaRes => setMeta(metaRes.data)).catch(() => {});
    } catch (err) {
      setMsg({ type: 'error', text: err?.response?.data?.error || 'Failed to save sleep & fatigue data.' });
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setMsg({ type: '', text: '' });
    setLoading(true);
    try {
      const saved = await addStudySession(form);
      setSavedSessionId(saved.data.session_id);
      setMsg({ type: 'success', text: 'Study session recorded and integrated into context.' });
      const res = await getStudySessions();
      setSessions(res.data.sessions || []);
      getDashboardMeta().then(metaRes => setMeta(metaRes.data)).catch(() => {});
    } catch (err) {
      setMsg({ type: 'error', text: err?.response?.data?.error || 'Failed to save session.' });
    } finally {
      setLoading(false);
    }
  };

  const handleQuizLink = event => {
    if (!form.subject.trim() || !form.duration_min) {
      event.preventDefault();
      setMsg({ type: 'error', text: 'Enter the subject and study duration before starting a quiz.' });
    }
  };

  const fatigue = meta?.fatigue_estimate || {};
  const commute = meta?.commute_status || {};
  const workload = meta?.workload_metrics || {};

  return (
    <div className="page-container ambient-bg">
      <NoiseOverlay />
      <main className="page-main" style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '2.5rem' }}>

        <div className="glass-panel" style={{ width: '100%', maxWidth: '850px', borderRadius: 'var(--radius-2xl)', padding: '2.5rem 3rem', position: 'relative' }}>
          
          <div style={{ textAlign: 'center', marginBottom: '2rem' }}>
            <span className="label-sm" style={{ color: 'var(--tertiary-fixed)', display: 'block', marginBottom: '0.25rem' }}>
              IN-APP STUDY ACTIVITY CAPTURE (PRD SECTION 6.7)
            </span>
            <h1 style={{ fontFamily: 'Newsreader, serif', fontSize: '2.2rem', color: 'var(--primary)', marginBottom: '0.4rem' }}>
              Confirm Study Session
            </h1>
            <p style={{ color: 'var(--on-surface-variant)', fontSize: '0.85rem' }}>
              Record a completed study session. Any wearable, timetable or commute context shown here comes from saved records.
            </p>
          </div>

          {/* ── Context Signals (Derived from Trained Models & Integrations) ── */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(200px, 100%), 1fr))', gap: '1rem', marginBottom: '2rem' }}>
            <div style={{ background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.08)', borderRadius: 10, padding: '1rem' }}>
              <span style={{ fontSize: '0.72rem', textTransform: 'uppercase', color: 'var(--text-muted)' }}>Wearable fatigue context</span>
              <p style={{ margin: '0.25rem 0 0', fontWeight: 600, color: 'var(--accent)', fontSize: '1.05rem' }}>
                {fatigue.fatigue_label || 'No estimate yet'}
              </p>
              <span style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>{fatigue.message || 'Wearable sync is not connected. Optional sleep duration is the only manual fatigue-model input.'}</span>
              <span style={{ display: 'block', fontSize: '0.7rem', color: 'var(--text-muted)', marginTop: '.3rem' }}>{fatigue.features_directly_observed ?? fatigue.features_available ?? 0}/{fatigue.features_total || 16} directly observed · {fatigue.features_inferred_from_history || 0} inferred from your history · {fatigue.confidence == null ? 'no confidence estimate' : `${fatigue.confidence}% class confidence`}</span>
            </div>

            <div style={{ background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.08)', borderRadius: 10, padding: '1rem' }}>
              <span style={{ fontSize: '0.72rem', textTransform: 'uppercase', color: 'var(--text-muted)' }}>Android Commute Trip</span>
              <p style={{ margin: '0.25rem 0 0', fontWeight: 600, color: 'var(--text-primary)', fontSize: '1.05rem' }}>
                {commute.deviation_min != null ? `${commute.deviation_min > 0 ? '+' : ''}${commute.deviation_min} min deviation` : 'No commute record'}
              </p>
              <span style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>{commute.expected_duration_min != null ? `Recorded route estimate: ${commute.expected_duration_min}m` : 'No route estimate recorded'}</span>
            </div>

            <div style={{ background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.08)', borderRadius: 10, padding: '1rem' }}>
              <span style={{ fontSize: '0.72rem', textTransform: 'uppercase', color: 'var(--text-muted)' }}>Academic Timetable Load</span>
              <p style={{ margin: '0.25rem 0 0', fontWeight: 600, color: 'var(--text-primary)', fontSize: '1.05rem' }}>
                {workload.load_level || 'No schedule data'} ({workload.workload_score ?? 0} / 100)
              </p>
              <span style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>{workload.class_hours_day ?? 0}h scheduled classes</span>
            </div>
          </div>

          {/* ── Pending Auto-Captured Candidate Sessions ── */}
          {candidates.length > 0 && (
            <section style={{
              marginBottom: '2rem', padding: '1.15rem 1.25rem', borderRadius: 12,
              background: 'rgba(180,145,90,0.08)', border: '1px solid rgba(180,145,90,0.32)',
            }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: '0.75rem', flexWrap: 'wrap', marginBottom: '0.75rem' }}>
                <div>
                  <span className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>AUTO-CAPTURED IN-APP ACTIVITY</span>
                  <h2 style={{ fontFamily: 'Newsreader, serif', fontSize: '1.25rem', color: 'var(--primary)', margin: '0.2rem 0 0' }}>
                    Pending Candidate Sessions ({candidates.length})
                  </h2>
                </div>
                <span style={{ fontSize: '0.73rem', color: 'var(--text-muted)' }}>Review and confirm with one click, or dismiss</span>
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.65rem' }}>
                {candidates.map(item => {
                  const edits = candidateEdits[item.id] || {};
                  const subjVal = edits.subject ?? item.subject ?? '';
                  const durVal = edits.duration_min ?? Math.max(1, Math.round(item.active_duration_min ?? item.duration_min ?? 1));
                  const busy = candidateBusyId === item.id;
                  return (
                    <div key={item.id} style={{
                      display: 'grid', gridTemplateColumns: 'minmax(160px, 1.4fr) minmax(95px, 0.7fr) auto',
                      gap: '0.65rem', alignItems: 'center', padding: '0.75rem',
                      background: 'rgba(17,20,14,0.55)', border: '1px solid rgba(255,255,255,0.08)', borderRadius: 10,
                    }}>
                      <div>
                        <input
                          className="ghost-input"
                          style={{ minHeight: 36, padding: '0.4rem 0.65rem', fontSize: '0.85rem' }}
                          list="study-subject-suggestions"
                          value={subjVal}
                          placeholder="Subject"
                          aria-label={`Candidate session ${item.id} subject`}
                          onChange={e => handleCandidateEdit(item.id, 'subject', e.target.value)}
                        />
                        <small style={{ display: 'block', fontSize: '0.68rem', color: 'var(--text-muted)', marginTop: '0.25rem' }}>
                          {item.topic ? `${item.topic} · ` : ''}
                          {item.start_time ? `Started ${item.start_time}` : `Captured ${item.created_at || ''}`}
                          {item.event_count != null ? ` · ${item.event_count} events` : ''}
                        </small>
                      </div>
                      <div>
                        <input
                          className="ghost-input"
                          style={{ minHeight: 36, padding: '0.4rem 0.65rem', fontSize: '0.85rem' }}
                          type="number"
                          min="1"
                          max="600"
                          step="1"
                          value={durVal}
                          aria-label={`Candidate session ${item.id} duration in minutes`}
                          onChange={e => handleCandidateEdit(item.id, 'duration_min', e.target.value)}
                        />
                        <small style={{ display: 'block', fontSize: '0.68rem', color: 'var(--text-muted)', marginTop: '0.25rem' }}>
                          active min
                        </small>
                      </div>
                      <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap' }}>
                        <button
                          type="button"
                          className="glow-button"
                          style={{ minHeight: 36, padding: '0.45rem 0.85rem', fontSize: '0.78rem' }}
                          disabled={busy}
                          onClick={() => handleConfirmCandidate(item)}
                        >
                          {busy ? 'Saving…' : 'Confirm'}
                        </button>
                        <button
                          type="button"
                          className="secondary-button"
                          style={{ minHeight: 36, padding: '0.45rem 0.75rem', fontSize: '0.78rem' }}
                          disabled={busy}
                          onClick={() => handleDismissCandidate(item.id)}
                        >
                          Dismiss
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr', gap: '1.5rem' }}>
              <div style={{ display: 'flex', flexDirection: 'column' }}>
                <label className="label-sm" htmlFor="study-subject" style={{ marginBottom: '0.5rem' }}>Subject Name</label>
                <input id="study-subject" className="ghost-input" name="subject" type="text" list="study-subject-suggestions" placeholder="Enter your subject" value={form.subject} onChange={handleChange} required />
                <datalist id="study-subject-suggestions">{subjects.map(subject => <option key={subject} value={subject} />)}</datalist>
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1.5rem' }}>
              <div style={{ display: 'flex', flexDirection: 'column' }}>
                <label className="label-sm" htmlFor="study-duration" style={{ marginBottom: '0.5rem' }}>Active Study Duration (Minutes)</label>
                <input id="study-duration" className="ghost-input" name="duration_min" type="number" min="1" max="600" step="1" value={form.duration_min} onChange={handleChange} required />
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', justifyContent: 'flex-end' }}>
                <Link to="/quiz-setup" onClick={handleQuizLink} state={{ studySession: { ...form, subject: form.subject.trim() }, studySessionId: savedSessionId }} style={{
                  display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '0.5rem',
                  fontSize: '0.78rem', letterSpacing: '0.05em', textTransform: 'uppercase',
                  color: 'var(--accent)', border: '1px solid var(--accent)',
                  padding: '0.75rem 1rem', borderRadius: 8, textDecoration: 'none',
                }}>
                  Test this subject with a quiz
                </Link>
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'minmax(180px, 320px)', gap: '1rem' }}>
              <div><label className="label-sm" htmlFor="study-sleep" style={{ marginBottom: '.5rem' }}>Sleep last night (hours, optional)</label>
                <input id="study-sleep" className="ghost-input" name="sleep_hours" type="number" min="0" max="18" step="0.5" placeholder="Optional" value={form.sleep_hours} onChange={handleChange} /></div>
            </div>
            <details style={{ border: '1px solid rgba(255,255,255,.1)', borderRadius: 10, padding: '1rem' }}>
              <summary style={{ cursor: 'pointer', color: 'var(--primary)', fontWeight: 600 }}>Optional manual fatigue inputs (no wearable)</summary>
              <p className="text-xs text-on-surface-variant" style={{ margin: '.65rem 0 1rem' }}>
                Enter up to three values you know for the previous day. CogniSync compares them with your saved health history and uses the closest prior record to fill missing signals when possible; otherwise the trained model uses its median imputer. Your tiredness report is optional for prediction, but needed to use this row as a labeled personalization example. This is experimental, not medical advice.
              </p>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '.8rem' }}>
                {[
                  ['total_steps', 'Total steps (phone estimate)', '0', '100000', '1'],
                  ['sedentary_minutes', 'Sedentary minutes', '0', '1440', '1'],
                ].map(([name, label, min, max, step]) => <div key={name}>
                  <label className="label-sm" htmlFor={`fatigue-${name}`} style={{ marginBottom: '.35rem' }}>{label}</label>
                  <input id={`fatigue-${name}`} className="ghost-input" name={name} type="number" min={min} max={max} step={step} value={form[name]} onChange={handleChange} placeholder="Optional" />
                </div>)}
                <div>
                  <label className="label-sm" htmlFor="fatigue-label" style={{ marginBottom: '.35rem' }}>How tired were you yesterday?</label>
                  <select id="fatigue-label" className="ghost-select" name="fatigue_label_code" value={form.fatigue_label_code} onChange={handleChange}>
                    <option value="">Optional</option>
                    <option value="0">Not at all</option>
                    <option value="1">A little bit</option>
                    <option value="2">Somewhat</option>
                    <option value="3">Quite a bit</option>
                    <option value="4">Very much</option>
                  </select>
                </div>
              </div>
            </details>

            {msg.text && (
              <p className={msg.type === 'error' ? 'msg-error' : 'msg-success'} style={{ textAlign: 'center' }}>
                {msg.text}
              </p>
            )}

            <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap', marginTop: '0.5rem' }}>
              <button className="glow-button" type="submit" disabled={loading} style={{ flex: 2 }}>
                {loading ? 'Confirming…' : 'Confirm & Save Study Session'}
              </button>
              <button
                className="secondary-button"
                type="button"
                disabled={loading}
                onClick={handleSaveFatigueOnly}
                style={{ flex: 1 }}
              >
                Save Sleep &amp; Fatigue Only
              </button>
            </div>
          </form>
        </div>

        {/* ── Recent Confirmed Sessions ── */}
        <div className="glass-panel" style={{ width: '100%', maxWidth: '850px', borderRadius: 'var(--radius-xl)', padding: '1.5rem 2rem' }}>
          <h2 style={{ fontFamily: 'Newsreader, serif', fontSize: '1.35rem', color: 'var(--primary)', marginBottom: '1rem' }}>
            Recent Confirmed Sessions
          </h2>
          {sessions.length > 0 ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
              {sessions.map(s => (
                <button key={s.id} type="button" onClick={() => setSelectedSession(s)} aria-label={`Review study session for ${s.subject}`}
                  style={{ display: 'flex', width: '100%', justifyContent: 'space-between', alignItems: 'center', gap: '1rem', padding: '0.75rem 1rem', background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.08)', borderRadius: 8, color: 'inherit', textAlign: 'left', cursor: 'pointer' }}>
                  <div>
                    <span style={{ fontWeight: 600, fontSize: '0.9rem' }}>{s.subject}</span>
                    <span style={{ display: 'block', fontSize: '0.72rem', color: 'var(--text-muted)' }}>Recorded {s.created_at} · Click to review session</span>
                  </div>
                  <span style={{ fontSize: '0.85rem', color: 'var(--accent)', fontWeight: 600 }}>
                    {s.duration_min} mins <span aria-hidden="true">↗</span>
                  </span>
                </button>
              ))}
            </div>
          ) : (
            <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>No study sessions confirmed yet.</p>
          )}
        </div>

        {selectedSession && <div role="presentation" onMouseDown={event => { if (event.target === event.currentTarget) setSelectedSession(null); }}
          style={{ position: 'fixed', inset: 0, zIndex: 1000, display: 'grid', placeItems: 'center', padding: '1rem', background: 'rgba(0,0,0,.72)', backdropFilter: 'blur(7px)' }}>
          <section role="dialog" aria-modal="true" aria-labelledby="session-detail-title" className="glass-panel"
            style={{ width: 'min(760px, 100%)', maxHeight: '88vh', overflowY: 'auto', borderRadius: 'var(--radius-2xl)', padding: 'clamp(1.2rem, 4vw, 2rem)', boxShadow: '0 24px 90px rgba(0,0,0,.55)' }}>
            <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '1rem', marginBottom: '1.25rem' }}>
              <div>
                <span className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>CONFIRMED STUDY SESSION</span>
                <h2 id="session-detail-title" style={{ fontFamily: 'Newsreader, serif', fontSize: '2rem', color: 'var(--primary)', marginTop: '.25rem' }}>{selectedSession.subject}</h2>
                <p style={{ color: 'var(--text-muted)', fontSize: '.8rem', marginTop: '.25rem' }}>Review the details recorded for this session.</p>
              </div>
              <button type="button" className="secondary-button" onClick={() => setSelectedSession(null)} aria-label="Close session details">Close</button>
            </header>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(210px, 100%), 1fr))', gap: '.75rem' }}>
              {[
                ['Subject', selectedSession.subject],
                ['Topic / chapter', selectedSession.topic],
                ['Active study duration', selectedSession.duration_min == null ? null : `${selectedSession.duration_min} minutes`],
                ['Session start', selectedSession.start_time],
                ['Saved at', selectedSession.created_at],
                ['Sleep last night', selectedSession.sleep_hours == null ? null : `${selectedSession.sleep_hours} hours`],
                ['Sleep efficiency', selectedSession.sleep_efficiency_pct == null ? null : `${selectedSession.sleep_efficiency_pct}%`],
                ['Sleep fragmentation', selectedSession.sleep_fragmentation_index],
                ['Sleep onset latency', selectedSession.sleep_onset_latency_min == null ? null : `${selectedSession.sleep_onset_latency_min} min`],
                ['Total steps', selectedSession.total_steps],
                ['Active minutes', selectedSession.active_minutes],
                ['Moderate/vigorous activity', selectedSession.mvpa_minutes == null ? null : `${selectedSession.mvpa_minutes} min`],
                ['Sedentary minutes', selectedSession.sedentary_minutes],
                ['Tiredness self-report', selectedSession.fatigue_label_code == null ? null : ['Not at all', 'A little bit', 'Somewhat', 'Quite a bit', 'Very much'][selectedSession.fatigue_label_code]],
              ].map(([label, value]) => <div key={label} style={{ padding: '.85rem 1rem', borderRadius: 9, background: 'rgba(255,255,255,.045)', border: '1px solid rgba(255,255,255,.07)' }}>
                <span className="label-sm" style={{ fontSize: '.65rem' }}>{label}</span>
                <div style={{ color: value ? 'var(--on-surface-variant)' : 'var(--text-muted)', marginTop: '.35rem', overflowWrap: 'anywhere' }}>{value || 'Not recorded'}</div>
              </div>)}
            </div>
          </section>
        </div>}

      </main>
    </div>
  );
}

import { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { addStudySession, getStudySessions, getDashboardMeta, listSyllabuses } from '../api';
import NoiseOverlay from '../components/NoiseOverlay';

export default function StudyLogPage() {
  const [form, setForm] = useState({
    subject: '',
    duration_min: '',
    sleep_hours: '',
    sleep_quality: '',
    rested_rating: '',
  });
  const [meta, setMeta]       = useState(null);
  const [sessions, setSessions] = useState([]);
  const [msg, setMsg]         = useState({ type: '', text: '' });
  const [loading, setLoading] = useState(false);
  const [subjects, setSubjects] = useState([]);
  const [savedSessionId, setSavedSessionId] = useState(null);

  useEffect(() => {
    getDashboardMeta().then(res => setMeta(res.data)).catch(() => {});
    getStudySessions().then(res => setSessions(res.data.sessions || [])).catch(() => {});
    listSyllabuses().then(res => {
      const available = [...new Set((res.data.syllabuses || []).map(f => f.subject).filter(subject => subject && subject !== 'Unclassified'))];
      setSubjects(available);
    }).catch(() => {});
  }, []);

  const handleChange = e => {
    setSavedSessionId(null);
    setForm(current => ({ ...current, [e.target.name]: e.target.value }));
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

  const fatigue = meta?.fatigue_status || {};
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
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '1rem', marginBottom: '2rem' }}>
            <div style={{ background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.08)', borderRadius: 10, padding: '1rem' }}>
              <span style={{ fontSize: '0.72rem', textTransform: 'uppercase', color: 'var(--text-muted)' }}>Readiness context</span>
              <p style={{ margin: '0.25rem 0 0', fontWeight: 600, color: 'var(--accent)', fontSize: '1.05rem' }}>
                {fatigue.fatigue_label || 'Insufficient data'} {fatigue.readiness_score != null ? `(${fatigue.readiness_score}% estimated readiness)` : ''}
              </p>
              <span style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>{fatigue.message || fatigue.model_used || 'Add manual sleep and restedness check-ins'}</span>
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

          <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr', gap: '1.5rem' }}>
              <div style={{ display: 'flex', flexDirection: 'column' }}>
                <label className="label-sm" style={{ marginBottom: '0.5rem' }}>Subject Name</label>
                <input className="ghost-input" name="subject" type="text" list="study-subject-suggestions" placeholder="Enter your subject" value={form.subject} onChange={handleChange} required />
                <datalist id="study-subject-suggestions">{subjects.map(subject => <option key={subject} value={subject} />)}</datalist>
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1.5rem' }}>
              <div style={{ display: 'flex', flexDirection: 'column' }}>
                <label className="label-sm" style={{ marginBottom: '0.5rem' }}>Active Study Duration (Minutes)</label>
                <input className="ghost-input" name="duration_min" type="number" min="10" max="300" step="5" value={form.duration_min} onChange={handleChange} required />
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

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '1rem' }}>
              <div><label className="label-sm" style={{ marginBottom: '.5rem' }}>Sleep last night (hours)</label>
                <input className="ghost-input" name="sleep_hours" type="number" min="0" max="18" step="0.5" placeholder="Optional" value={form.sleep_hours} onChange={handleChange} /></div>
              <div><label className="label-sm" style={{ marginBottom: '.5rem' }}>Sleep quality (1–5)</label>
                <select className="ghost-select" name="sleep_quality" value={form.sleep_quality} onChange={handleChange}><option value="">Optional</option>{[1,2,3,4,5].map(v => <option key={v} value={v}>{v}</option>)}</select></div>
              <div><label className="label-sm" style={{ marginBottom: '.5rem' }}>How rested? (1–5)</label>
                <select className="ghost-select" name="rested_rating" value={form.rested_rating} onChange={handleChange}><option value="">Optional</option>{[1,2,3,4,5].map(v => <option key={v} value={v}>{v}</option>)}</select></div>
            </div>
            <p style={{ color: 'var(--text-muted)', fontSize: '.76rem', marginTop: '-1rem' }}>Sleep and restedness are optional. The personal readiness model trains only when all three are recorded.</p>

            {msg.text && (
              <p className={msg.type === 'error' ? 'msg-error' : 'msg-success'} style={{ textAlign: 'center' }}>
                {msg.text}
              </p>
            )}

            <button className="glow-button" type="submit" disabled={loading} style={{ width: '100%', marginTop: '0.5rem' }}>
              {loading ? 'Confirming…' : 'Confirm & Save Study Session'}
            </button>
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
                <div key={s.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '0.65rem 1rem', background: 'rgba(255,255,255,0.03)', borderRadius: 6 }}>
                  <div>
                    <span style={{ fontWeight: 600, fontSize: '0.9rem' }}>{s.subject}</span>
                    <span style={{ display: 'block', fontSize: '0.72rem', color: 'var(--text-muted)' }}>Recorded on {s.created_at}</span>
                  </div>
                  <span style={{ fontSize: '0.85rem', color: 'var(--accent)', fontWeight: 600 }}>
                    {s.duration_min} mins
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>No study sessions confirmed yet.</p>
          )}
        </div>

      </main>
    </div>
  );
}

import { useCallback, useEffect, useRef, useState } from 'react';
import { Chart as ChartJS, CategoryScale, LinearScale, PointElement, LineElement, Tooltip, Legend } from 'chart.js';
import { Line } from 'react-chartjs-2';
import { getDashboardMeta, listSyllabuses, predictInstant } from '../api';
import NoiseOverlay from '../components/NoiseOverlay';
ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Tooltip, Legend);

export default function SimulatorPage() {
  const [hour, setHour] = useState(new Date().getHours());
  const [duration, setDuration] = useState(1);
  const [difficulty, setDifficulty] = useState(3);
  const [subjects, setSubjects] = useState([]);
  const [subject, setSubject] = useState('');
  const [meta, setMeta] = useState(null);
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const timer = useRef(null);
  useEffect(() => {
    getDashboardMeta().then(r => setMeta(r.data)).catch(() => {});
    listSyllabuses().then(r => {
      const values = [...new Set((r.data.syllabuses || []).map(file => file.subject).filter(Boolean))];
      setSubjects(values); setSubject(current => current || values[0] || '');
    }).catch(() => {});
  }, []);
  const run = useCallback(async () => {
    if (!subject) { setResult(null); return; }
    setLoading(true); setError('');
    try {
      const response = await predictInstant({ subject, study_hour: hour, study_duration: duration, subject_difficulty: difficulty });
      setResult(response.data);
    } catch (e) { setResult(null); setError(e?.response?.data?.error || 'Could not load this subject model.'); }
    finally { setLoading(false); }
  }, [subject, hour, duration, difficulty]);
  useEffect(() => {
    clearTimeout(timer.current); timer.current = setTimeout(run, 250);
    return () => clearTimeout(timer.current);
  }, [run]);
  const chart = result?.sweep_labels?.length ? {
    labels: result.sweep_labels,
    datasets: [{ label: 'Personalized next-quiz score', data: result.sweep_scores, borderColor: 'var(--accent)',
      backgroundColor: 'rgba(180,145,90,0.12)', fill: true, tension: .35, pointRadius: 3 }],
  } : null;
  const readiness = meta?.fatigue_status || {};
  const commute = meta?.commute_status || {};
  const workload = meta?.workload_metrics || {};
  const score = result?.status === 'personalized_subject_model' ? result.score : null;
  return <div className="page-main"><NoiseOverlay /><div className="ambient-bg" />
    <main style={{ maxWidth: 1050, margin: '0 auto', padding: '2.5rem 1.5rem' }}>
      <header style={{ marginBottom: '1.5rem' }}>
        <span className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>SUBJECT-SPECIFIC WHAT-IF PLANNER</span>
        <h1 className="newsreader" style={{ fontSize: '2.1rem', margin: '.4rem 0' }}>Next quiz score scenario</h1>
        <p style={{ color: 'var(--text-muted)', fontSize: '.88rem' }}>Per-student, per-subject Ridge regression, trained from linked quiz outcomes. No score is shown until there are at least 10 linked attempts.</p>
      </header>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(205px, 1fr))', gap: '1rem', marginBottom: '1.5rem' }}>
        <div className="glass-panel" style={{ padding: '1rem' }}><span className="label-sm">Personal readiness</span>
          <p style={{ marginTop: '.5rem', color: 'var(--on-surface-variant)' }}>{readiness.readiness_score == null ? (readiness.message || 'Insufficient manual check-ins') : readiness.readiness_score + '% estimated'}</p>
          <small style={{ color: 'var(--text-muted)' }}>{readiness.training_samples || 0} / 10 sleep/restedness check-ins</small></div>
        <div className="glass-panel" style={{ padding: '1rem' }}><span className="label-sm">Recorded commute</span>
          <p style={{ marginTop: '.5rem', color: 'var(--on-surface-variant)' }}>{commute.deviation_min == null ? 'No commute record' : commute.deviation_min + ' min deviation'}</p></div>
        <div className="glass-panel" style={{ padding: '1rem' }}><span className="label-sm">Academic workload</span>
          <p style={{ marginTop: '.5rem', color: 'var(--on-surface-variant)' }}>{workload.load_level || 'No schedule data'} · {workload.workload_score ?? 0}/100</p></div>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(280px, 1fr) minmax(280px, .9fr)', gap: '1.25rem', alignItems: 'start' }}>
        <section className="glass-panel" style={{ padding: '1.5rem' }}>
          <label className="label-sm">Subject</label>
          <select className="ghost-select" value={subject} onChange={e => setSubject(e.target.value)}>
            <option value="">Choose a classified subject</option>{subjects.map(s => <option key={s} value={s}>{s}</option>)}
          </select>
          <div style={{ display: 'grid', gap: '1.5rem', marginTop: '1.5rem' }}>
            <label>Planned study time: {String(hour).padStart(2, '0')}:00
              <input type="range" min="0" max="23" value={hour} onChange={e => setHour(Number(e.target.value))} /></label>
            <label>Planned duration: {duration} hours
              <input type="range" min=".5" max="5" step=".5" value={duration} onChange={e => setDuration(Number(e.target.value))} /></label>
            <label>Quiz difficulty: {difficulty}/5
              <input type="range" min="1" max="5" step="1" value={difficulty} onChange={e => setDifficulty(Number(e.target.value))} /></label>
          </div>
        </section>
        <section className="glass-panel" style={{ padding: '1.5rem', textAlign: 'center' }}>
          <h2 style={{ fontSize: '1rem' }}>{subject || 'Choose a subject'}</h2>
          {loading && <p style={{ color: 'var(--text-muted)' }}>Fitting model from recorded quiz attempts…</p>}
          <div style={{ textAlign: 'center', padding: '1.5rem 0' }}>
            <div style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', flexDirection: 'column',
              width: 170, height: 170, borderRadius: '50%', border: '5px solid ' + (score == null ? 'rgba(255,255,255,.08)' : 'var(--accent)') }}>
              <strong style={{ fontSize: score == null ? '.9rem' : '2.8rem', color: 'var(--accent)' }}>{score == null ? 'Not trained' : Math.round(score) + '%'}</strong>
              <small style={{ color: 'var(--text-muted)' }}>Next quiz score</small>
            </div>
          </div>
          {result?.status === 'insufficient_data' && <p style={{ color: 'var(--on-surface-variant)' }}>{result.message} ({result.training_samples}/{result.minimum_samples})</p>}
          {result?.status === 'personalized_subject_model' && <p style={{ color: 'var(--text-muted)', fontSize: '.8rem' }}>{result.training_samples} linked attempts. Ridge model refits on each estimate.</p>}
          {error && <p className="msg-error">{error}</p>}
          {!subject && <p style={{ color: 'var(--text-muted)' }}>Upload a course PDF to choose its classified subject.</p>}
        </section>
      </div>
      {chart && <section className="glass-panel" style={{ marginTop: '1.25rem', padding: '1.5rem' }}>
        <h2 style={{ fontSize: '1rem', marginBottom: '1rem' }}>Model estimate by study hour</h2>
        <Line data={chart} options={{ responsive: true, plugins: { legend: { display: false } },
          scales: { y: { min: 0, max: 100, ticks: { callback: value => value + '%' } } } }} />
      </section>}
      <p style={{ color: 'var(--text-muted)', fontSize: '.76rem', marginTop: '1.25rem' }}>
        Features use actual linked session records: duration, study hour, subject difficulty, sleep and quality check-ins,
        learned readiness when available, recorded academic workload, commute deviation, and prior subject quiz average.
        Missing optional measurements are imputed from this student's observed training rows.
      </p>
    </main>
  </div>;
}

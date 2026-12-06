import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Chart as ChartJS, CategoryScale, LinearScale, PointElement, LineElement, Tooltip, Legend } from 'chart.js';
import { Line } from 'react-chartjs-2';
import { getDashboardMeta, listSyllabuses, listScorePredictions, predictInstant, getRetentionScenario } from '../api';
import NoiseOverlay from '../components/NoiseOverlay';
ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Tooltip, Legend);

export default function SimulatorPage() {
  const [hour, setHour] = useState(new Date().getHours());
  const [duration, setDuration] = useState(1);
  const [difficulty, setDifficulty] = useState(3);
  const [commuteDuration, setCommuteDuration] = useState('');
  const [subjects, setSubjects] = useState([]);
  const [subject, setSubject] = useState('');
  const [meta, setMeta] = useState(null);
  const [result, setResult] = useState(null);
  const [retentionScenario, setRetentionScenario] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [savingForecast, setSavingForecast] = useState(false);
  const [savedForecast, setSavedForecast] = useState(null);
  const [forecastMessage, setForecastMessage] = useState('');
  const [forecastHistory, setForecastHistory] = useState({ predictions: [], metrics: {} });
  const timer = useRef(null);
  useEffect(() => {
    getDashboardMeta().then(r => {
      setMeta(r.data);
      if (r.data.commute_status?.actual_duration_min != null) {
        setCommuteDuration(current => current === '' ? String(r.data.commute_status.actual_duration_min) : current);
      }
    }).catch(() => {});
    listSyllabuses().then(r => {
      const values = [...new Set((r.data.syllabuses || []).map(file => file.subject).filter(Boolean))];
      setSubjects(values); setSubject(current => current || values[0] || '');
    }).catch(() => {});
  }, []);
  useEffect(() => {
    if (!subject) { setForecastHistory({ predictions: [], metrics: {} }); return; }
    listScorePredictions(subject).then(response => setForecastHistory(response.data))
      .catch(() => setForecastHistory({ predictions: [], metrics: {} }));
  }, [subject]);
  const run = useCallback(async () => {
    if (!subject) { setResult(null); return; }
    setLoading(true); setError('');
    try {
      const response = await predictInstant({ subject, study_hour: hour, study_duration: duration, subject_difficulty: difficulty });
      setResult(response.data);
    } catch (e) { setResult(null); setError(e?.response?.data?.error || 'Could not load this subject model.'); }
    finally { setLoading(false); }
  }, [subject, hour, duration, difficulty]);
  const recordForecast = async () => {
    setSavingForecast(true); setForecastMessage('');
    try {
      const response = await predictInstant({ subject, study_hour: hour, study_duration: duration,
        subject_difficulty: difficulty, record_prediction: true });
      if (!response.data.prediction_id) {
        setForecastMessage(response.data.message || 'A forecast is available after the model has enough quiz attempts.');
        return;
      }
      setSavedForecast({ id: response.data.prediction_id, score: response.data.score, subject });
      setForecastMessage(`Forecast #${response.data.prediction_id} saved for ${subject}.`);
      setResult(response.data);
      const history = await listScorePredictions(subject);
      setForecastHistory(history.data);
    } catch (e) {
      setForecastMessage(e?.response?.data?.error || 'Could not save this forecast.');
    } finally { setSavingForecast(false); }
  };
  useEffect(() => {
    clearTimeout(timer.current); timer.current = setTimeout(run, 250);
    return () => clearTimeout(timer.current);
  }, [run]);
  useEffect(() => {
    if (!meta) return undefined;
    const timeout = setTimeout(() => {
      getRetentionScenario({ study_hour: hour, study_duration: duration,
        subject_difficulty: difficulty,
        commute_duration_min: commuteDuration === '' ? null : Number(commuteDuration) })
        .then(response => setRetentionScenario(response.data))
        .catch(() => setRetentionScenario(null));
    }, 250);
    return () => clearTimeout(timeout);
  }, [meta, hour, duration, difficulty, commuteDuration]);
  const chart = result?.sweep_labels?.length ? {
    labels: result.sweep_labels,
    datasets: [{ label: 'Personalized next-quiz score', data: result.sweep_scores, borderColor: 'var(--accent)',
      backgroundColor: 'rgba(180,145,90,0.12)', fill: true, tension: .35, pointRadius: 3 }],
  } : null;
  const fatigue = meta?.fatigue_estimate || {};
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
        <div className="glass-panel" style={{ padding: '1rem' }}><span className="label-sm">Wearable fatigue estimate</span>
          <p style={{ marginTop: '.5rem', color: 'var(--on-surface-variant)' }}>{fatigue.fatigue_label || fatigue.message || 'No estimate available'}</p>
          <small style={{ color: 'var(--text-muted)' }}>{fatigue.features_available || 0}/{fatigue.features_total || 16} model features available{fatigue.confidence == null ? '' : ` · ${fatigue.confidence}% class confidence`}</small></div>
        <div className="glass-panel" style={{ padding: '1rem' }}><span className="label-sm">Recorded commute</span>
          <p style={{ marginTop: '.5rem', color: 'var(--on-surface-variant)' }}>{commute.deviation_min == null ? 'No commute record' : commute.deviation_min + ' min deviation'}</p></div>
        <div className="glass-panel" style={{ padding: '1rem' }}><span className="label-sm">Academic workload</span>
          <p style={{ marginTop: '.5rem', color: 'var(--on-surface-variant)' }}>{workload.load_level || 'No schedule data'} · {workload.workload_score ?? 0}/100</p></div>
      </div>
      <section className="glass-panel" style={{ padding: '1.25rem 1.5rem', marginBottom: '1.5rem' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '1rem', flexWrap: 'wrap' }}>
          <div>
            <span className="label-sm">OVERALL RETENTION SCENARIO INDEX</span>
            <h2 style={{ fontFamily: 'Newsreader, serif', fontSize: '1.65rem', margin: '.35rem 0' }}>
              {retentionScenario?.retention_index == null ? (retentionScenario?.message || 'Waiting for saved context') : `${retentionScenario.retention_index} / 100`}
            </h2>
            <p style={{ color: 'var(--text-muted)', fontSize: '.78rem', margin: 0 }}>
              {retentionScenario?.component_count ?? 0}/{retentionScenario?.component_total ?? 4} real-data components available
              {retentionScenario?.available_study_hours == null ? '' : ` · ${retentionScenario.available_study_hours}h uncommitted waking time`}
            </p>
          </div>
          <div style={{ display: 'flex', gap: '.75rem', flexWrap: 'wrap' }}>
            {Object.entries(retentionScenario?.components || {}).map(([key, value]) => (
              <span key={key} style={{ padding: '.5rem .7rem', borderRadius: 8, background: 'rgba(255,255,255,.04)', fontSize: '.72rem', color: 'var(--on-surface-variant)' }}>
                {key.replaceAll('_', ' ')}: {value}
              </span>
            ))}
          </div>
        </div>
        {retentionScenario?.score_model_subjects?.length > 0 && <small style={{ display: 'block', color: 'var(--text-muted)', marginTop: '.45rem' }}>
          Score context averages {retentionScenario.score_model_subjects.length} trained subject model{retentionScenario.score_model_subjects.length === 1 ? '' : 's'}.
        </small>}
        {retentionScenario?.study_time_conflict && <p style={{ color: '#fbbf24', fontSize: '.78rem', marginBottom: 0 }}>The selected study hour overlaps a saved class.</p>}
        <p style={{ color: 'var(--text-muted)', fontSize: '.72rem', margin: '.8rem 0 0' }}>
          {retentionScenario?.warning || 'This experimental index combines available model and schedule context. It is not a measured delayed-quiz retention score.'}
        </p>
      </section>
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
            <label>Scenario commute duration (minutes)
              <input className="ghost-input" type="number" min="0" max="600" step="5" value={commuteDuration}
                placeholder="No recorded commute" onChange={e => setCommuteDuration(e.target.value)} />
              <small style={{ color: 'var(--text-muted)' }}>Starts from the latest saved commute when available. This changes the what-if only.</small>
            </label>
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
          {result?.status === 'personalized_subject_model' && <small style={{ display: 'block', color: 'var(--text-muted)', marginTop: '.35rem' }}>
            {result.calibration_applied
              ? `Personal bias correction active: ${result.bias_correction > 0 ? '+' : ''}${result.bias_correction} points from ${result.calibration_samples} matched forecasts.`
              : `${result.calibration_samples || 0}/${result.calibration_minimum || 5} matched forecasts before bias correction.`}
          </small>}
          {result?.status === 'personalized_subject_model' && <button type="button" className="secondary-button"
            onClick={recordForecast} disabled={savingForecast || loading} style={{ marginTop: '.5rem' }}>
            {savingForecast ? 'Saving forecast…' : 'Record this forecast for my next quiz'}
          </button>}
          {forecastMessage && <p role="status" style={{ color: 'var(--on-surface-variant)', fontSize: '.82rem' }}>{forecastMessage}</p>}
          {savedForecast?.subject === subject && <Link to="/quiz-setup" state={{ subject, scorePredictionId: savedForecast.id }} className="glow-button" style={{ display: 'inline-block', marginTop: '.5rem', textDecoration: 'none' }}>
            Build a quiz to compare with {Number(savedForecast.score).toFixed(1)}%
          </Link>}
          {error && <p className="msg-error">{error}</p>}
          {!subject && <p style={{ color: 'var(--text-muted)' }}>Upload a course PDF to choose its classified subject.</p>}
        </section>
      </div>
      {chart && <section className="glass-panel" style={{ marginTop: '1.25rem', padding: '1.5rem' }}>
        <h2 style={{ fontSize: '1rem', marginBottom: '1rem' }}>Model estimate by study hour</h2>
        <Line data={chart} options={{ responsive: true, plugins: { legend: { display: false } },
          scales: { y: { min: 0, max: 100, ticks: { callback: value => value + '%' } } } }} />
      </section>}
      {subject && <section className="glass-panel" style={{ marginTop: '1.25rem', padding: '1.5rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: '1rem', flexWrap: 'wrap' }}>
          <div><span className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>CLOSED SCORE LOOP</span>
            <h2 style={{ fontSize: '1.1rem', marginTop: '.35rem' }}>Forecasts and actual quiz results · {subject}</h2></div>
          <div style={{ color: 'var(--text-muted)', fontSize: '.78rem' }}>
            {forecastHistory.metrics?.resolved_count || 0} matched · MAE {forecastHistory.metrics?.mae == null ? '—' : `${forecastHistory.metrics.mae} pts`}
            {forecastHistory.metrics?.mean_error != null && ` · signed error ${forecastHistory.metrics.mean_error > 0 ? '+' : ''}${forecastHistory.metrics.mean_error} pts`}
          </div>
        </div>
        <p style={{ color: 'var(--text-muted)', fontSize: '.76rem' }}>Positive signed error means the model predicted higher than the actual score. After {result?.calibration_minimum || 5} matched forecasts, the model applies this student's mean residual as a subject-specific bias correction.</p>
        {forecastHistory.predictions?.length ? <div style={{ display: 'grid', gap: '.5rem', marginTop: '.75rem' }}>
          {forecastHistory.predictions.slice(0, 8).map(item => <div key={item.id} style={{ display: 'flex', justifyContent: 'space-between', gap: '1rem', flexWrap: 'wrap', padding: '.65rem .8rem', borderRadius: 8, background: 'rgba(255,255,255,.035)' }}>
            <span style={{ color: 'var(--on-surface-variant)', fontSize: '.82rem' }}>#{item.id} · predicted {Number(item.predicted_score).toFixed(1)}% · {item.created_at}</span>
            <span style={{ color: 'var(--text-muted)', fontSize: '.82rem' }}>{item.actual_score == null ? 'Waiting for a quiz result' : `actual ${Number(item.actual_score).toFixed(1)}% · error ${item.prediction_error > 0 ? '+' : ''}${Number(item.prediction_error).toFixed(1)} pts`}</span>
          </div>)}
        </div> : <p style={{ color: 'var(--text-muted)', fontSize: '.82rem', marginTop: '.75rem' }}>Record a forecast to compare it with a later quiz result.</p>}
      </section>}
      <p style={{ color: 'var(--text-muted)', fontSize: '.76rem', marginTop: '1.25rem' }}>
        Scenario controls are subject, planned study hour, duration, and quiz difficulty. The model also uses each linked attempt's
        recorded sleep duration, fatigue-derived readiness when available, academic workload, commute deviation, prior average
        quiz score for this subject. Sleep, workload, and commute features are optional; missing values are imputed from this
        student's training records. At least 10 eligible linked attempts are required for this subject.
      </p>
    </main>
  </div>;
}

import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Chart as ChartJS, CategoryScale, LinearScale, PointElement, LineElement, Tooltip, Legend } from 'chart.js';
import { Line } from 'react-chartjs-2';
import {
  getDashboardMeta,
  listSyllabuses,
  getQuizHistory,
  getStudySessions,
  listScorePredictions,
  predictInstant,
  getRetentionScenario,
  predictDelayedRetention,
  getModelStatus,
} from '../api';
import NoiseOverlay from '../components/NoiseOverlay';

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Tooltip, Legend);

const DELAY_OPTIONS = [1, 3, 7, 14];

function AttributionBars({ attributions, method, note }) {
  if (!attributions || attributions.length === 0) return null;
  const maxAbs = Math.max(1, ...attributions.map(item => Math.abs(Number(item.contribution) || 0)));
  const methodLabel = method === 'shap_linear' || method === 'shap_tree'
    ? 'SHAP values'
    : 'Linear feature attribution';

  return (
    <div style={{ marginTop: '1.25rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: '0.75rem', flexWrap: 'wrap', marginBottom: '0.5rem' }}>
        <div>
          <span className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>FEATURE CONTRIBUTIONS</span>
          <h3 style={{ fontSize: '1.05rem', margin: '0.2rem 0 0' }}>What moved this forecast</h3>
        </div>
        <span style={{
          fontSize: '0.7rem', padding: '0.22rem 0.6rem', borderRadius: 999,
          background: 'rgba(191,205,143,0.12)', border: '1px solid rgba(219,233,169,0.25)',
          color: 'var(--secondary-fixed)', fontWeight: 600,
        }}>
          {methodLabel}
        </span>
      </div>

      <p style={{
        fontSize: '0.76rem', color: 'var(--tertiary)', margin: '0 0 0.85rem',
        padding: '0.5rem 0.75rem', borderRadius: 8,
        background: 'rgba(215,195,176,0.08)', border: '1px solid rgba(215,195,176,0.2)',
      }}>
        <strong>Disclaimer:</strong> Shows model behavior, not causal proof.{note ? ` ${note}` : ''}
      </p>

      <div style={{ display: 'grid', gap: '0.55rem' }}>
        {attributions.map(item => {
          const contrib = Number(item.contribution) || 0;
          const pct = Math.min(100, (Math.abs(contrib) / maxAbs) * 100);
          const isPositive = contrib >= 0;
          return (
            <div key={item.feature} style={{
              display: 'grid', gridTemplateColumns: 'minmax(0, 1.2fr) minmax(0, 1.8fr) 72px',
              gap: '0.65rem', alignItems: 'center', fontSize: '0.8rem',
            }}>
              <div style={{ overflow: 'hidden' }}>
                <span style={{ color: 'var(--on-surface)', fontWeight: 500, display: 'block', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {item.label || item.feature}
                </span>
                <small style={{ color: 'var(--text-muted)', fontSize: '0.68rem' }}>
                  {item.value == null ? 'Imputed from history' : `Value: ${item.value}`}
                </small>
              </div>

              {/* Diverging bar from center 0 line */}
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1px 1fr', alignItems: 'center', height: 14, background: 'rgba(255,255,255,0.04)', borderRadius: 6, overflow: 'hidden' }}>
                <div style={{ display: 'flex', justifyContent: 'flex-end', height: '100%' }}>
                  {!isPositive && (
                    <div style={{
                      width: `${pct}%`, height: '100%',
                      background: 'linear-gradient(90deg, rgba(248,113,113,0.85), rgba(248,113,113,0.45))',
                      borderRadius: '4px 0 0 4px',
                    }} />
                  )}
                </div>
                <div style={{ height: '100%', background: 'rgba(255,255,255,0.28)' }} />
                <div style={{ display: 'flex', justifyContent: 'flex-start', height: '100%' }}>
                  {isPositive && (
                    <div style={{
                      width: `${pct}%`, height: '100%',
                      background: 'linear-gradient(90deg, rgba(191,205,143,0.5), rgba(219,233,169,0.9))',
                      borderRadius: '0 4px 4px 0',
                    }} />
                  )}
                </div>
              </div>

              <span style={{
                textAlign: 'right', fontWeight: 600, fontVariantNumeric: 'tabular-nums',
                color: contrib > 0 ? '#dbe9b2' : contrib < 0 ? '#f87171' : 'var(--text-muted)',
              }}>
                {contrib > 0 ? '+' : ''}{contrib.toFixed(1)} pts
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function StatusBadge({ label, status }) {
  const palette = status === 'active'
    ? { bg: 'rgba(191,205,143,0.16)', border: 'rgba(219,233,169,0.34)', color: '#dbe9b2' }
    : status === 'pretrained_shared'
      ? { bg: 'rgba(215,195,176,0.14)', border: 'rgba(215,195,176,0.32)', color: '#f1dfc9' }
      : { bg: 'rgba(255,255,255,0.06)', border: 'rgba(255,255,255,0.16)', color: 'var(--on-surface-variant)' };
  return (
    <span style={{
      display: 'inline-flex', alignItems: 'center', gap: '0.35rem',
      padding: '0.28rem 0.7rem', borderRadius: 999,
      background: palette.bg, border: `1px solid ${palette.border}`,
      color: palette.color, fontSize: '0.72rem', fontWeight: 600,
    }}>
      {label}
    </span>
  );
}

export default function SimulatorPage() {
  const [hour, setHour] = useState(new Date().getHours());
  const [duration, setDuration] = useState(1);
  const [difficulty, setDifficulty] = useState(3);
  const [commuteDuration, setCommuteDuration] = useState('');
  const [subjects, setSubjects] = useState([]);
  const [subject, setSubject] = useState('');
  const [meta, setMeta] = useState(null);
  const [modelStatus, setModelStatus] = useState(null);
  const [result, setResult] = useState(null);
  const [retentionScenario, setRetentionScenario] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [savingForecast, setSavingForecast] = useState(false);
  const [savedForecast, setSavedForecast] = useState(null);
  const [forecastMessage, setForecastMessage] = useState('');
  const [forecastHistory, setForecastHistory] = useState({ predictions: [], metrics: {} });

  // Delayed Retention Scenario state
  const [delayDays, setDelayDays] = useState(3);
  const [delayedInitialScore, setDelayedInitialScore] = useState('');
  const [delayedResult, setDelayedResult] = useState(null);
  const [delayedLoading, setDelayedLoading] = useState(false);
  const [delayedError, setDelayedError] = useState('');

  const timer = useRef(null);

  useEffect(() => {
    getDashboardMeta().then(r => {
      setMeta(r.data);
      if (r.data.commute_status?.actual_duration_min != null) {
        setCommuteDuration(current => current === '' ? String(r.data.commute_status.actual_duration_min) : current);
      }
    }).catch(() => {});
    Promise.allSettled([listSyllabuses(), getQuizHistory(), getStudySessions()]).then(results => {
      const [files, quizzes, sessions] = results;
      const values = [
        ...(files.status === 'fulfilled' ? (files.value.data.syllabuses || []).map(file => file.subject) : []),
        ...(quizzes.status === 'fulfilled' ? (quizzes.value.data.attempts || quizzes.value.data.history || []).map(item => item.subject) : []),
        ...(sessions.status === 'fulfilled' ? (sessions.value.data.sessions || []).map(item => item.subject) : []),
      ];
      const available = [...new Set(values.map(value => String(value || '').trim()).filter(Boolean))]
        .sort((a, b) => a.localeCompare(b));
      setSubjects(available);
      setSubject(current => current && available.includes(current) ? current : (available[0] || ''));
    });
  }, []);

  const subjectModelStatus = (modelStatus?.next_quiz_score?.subjects || [])
    .find(item => item.subject?.toLowerCase() === subject.toLowerCase());

  useEffect(() => {
    getModelStatus(subject ? { subject } : {})
      .then(res => setModelStatus(res.data))
      .catch(() => setModelStatus(null));
  }, [subject]);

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
      const response = await predictInstant({
        subject, study_hour: hour, study_duration: duration,
        subject_difficulty: difficulty, record_prediction: true,
      });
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
      getRetentionScenario({
        study_hour: hour, study_duration: duration,
        subject_difficulty: difficulty,
        commute_duration_min: commuteDuration === '' ? null : Number(commuteDuration),
      })
        .then(response => setRetentionScenario(response.data))
        .catch(() => setRetentionScenario(null));
    }, 250);
    return () => clearTimeout(timeout);
  }, [meta, hour, duration, difficulty, commuteDuration]);

  // Run delayed retention forecast whenever controls change
  useEffect(() => {
    const timeout = setTimeout(() => {
      setDelayedLoading(true);
      setDelayedError('');
      const payload = {
        subject: subject || undefined,
        delay_interval_days: delayDays,
        study_duration_hrs: duration,
        subject_difficulty: difficulty,
      };
      if (delayedInitialScore !== '') {
        payload.initial_score = Number(delayedInitialScore);
      }
      predictDelayedRetention(payload)
        .then(res => setDelayedResult(res.data))
        .catch(e => {
          setDelayedResult(null);
          setDelayedError(e?.response?.data?.error || 'Could not evaluate delayed retention scenario.');
        })
        .finally(() => setDelayedLoading(false));
    }, 280);
    return () => clearTimeout(timeout);
  }, [subject, delayDays, duration, difficulty, delayedInitialScore]);

  const chart = result?.sweep_labels?.length ? {
    labels: result.sweep_labels,
    datasets: [{
      label: 'Personalized next-quiz score',
      data: result.sweep_scores,
      borderColor: '#b4915a',
      backgroundColor: 'rgba(180,145,90,0.12)',
      fill: true,
      tension: .35,
      pointRadius: 3,
    }],
  } : null;

  const fatigue = meta?.fatigue_estimate || {};
  const commute = meta?.commute_status || {};
  const workload = meta?.workload_metrics || {};
  const score = result?.status === 'personalized_subject_model' ? result.score : null;
  const interval = result?.prediction_interval || null;
  const evalMetrics = result?.evaluation_metrics || null;
  const baselineMetrics = result?.baseline_metrics || null;

  const scoreModelStatus = modelStatus?.next_quiz_score || modelStatus?.score || null;
  const delayedModelStatus = modelStatus?.delayed_retention || null;
  const fatigueModelStatus = modelStatus?.fatigue || null;

  const delayedScore = delayedResult?.status === 'delayed_retention_model'
    ? (delayedResult.predicted_retention_score ?? delayedResult.score)
    : null;
  const delayedInterval = delayedResult?.prediction_interval || null;
  const delayedMinSamples = delayedResult?.minimum_samples || delayedModelStatus?.minimum_samples || 6;
  const delayedSamples = delayedResult?.training_samples ?? delayedModelStatus?.training_samples ?? 0;

  return (
    <div className="page-container ambient-bg">
      <NoiseOverlay />
      <main className="page-main" style={{ maxWidth: 1080 }}>
        <header style={{ marginBottom: '1.5rem' }}>
          <span className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>SUBJECT-SPECIFIC WHAT-IF PLANNER</span>
          <h1 className="newsreader" style={{ fontSize: '2.1rem', margin: '.4rem 0' }}>Next quiz score &amp; retention simulator</h1>
          <p style={{ color: 'var(--text-muted)', fontSize: '.88rem' }}>
            Per-student, per-subject models selected via chronological evaluation against baselines, with 80% conformal prediction intervals and non-causal feature attributions.
          </p>
          {modelStatus && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.55rem', marginTop: '0.85rem', alignItems: 'center' }}>
              <StatusBadge
                status={scoreModelStatus?.status}
                label={`Score model: ${scoreModelStatus?.status_label || scoreModelStatus?.status || 'Unknown'}${scoreModelStatus?.version ? ` · ${scoreModelStatus.version}` : ''}`}
              />
              <StatusBadge
                status={delayedModelStatus?.status}
                label={`Delayed retention: ${delayedModelStatus?.status_label || delayedModelStatus?.status || 'Unknown'} (${delayedModelStatus?.training_samples ?? 0}/${delayedModelStatus?.minimum_samples ?? 6})`}
              />
              <StatusBadge
                status={fatigueModelStatus?.status}
                label={`Fatigue: ${fatigueModelStatus?.status_label || 'Shared pretrained'}`}
              />
            </div>
          )}
        </header>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(205px, 100%), 1fr))', gap: '1rem', marginBottom: '1.5rem' }}>
          <div className="glass-panel" style={{ padding: '1rem' }}>
            <span className="label-sm">Wearable fatigue estimate</span>
            <p style={{ marginTop: '.5rem', color: 'var(--on-surface-variant)' }}>{fatigue.fatigue_label || fatigue.message || 'No estimate available'}</p>
            <small style={{ color: 'var(--text-muted)' }}>
              {fatigue.features_available || 0}/{fatigue.features_total || 16} model features available
              {fatigue.confidence == null ? '' : ` · ${fatigue.confidence}% class confidence`}
            </small>
          </div>
          <div className="glass-panel" style={{ padding: '1rem' }}>
            <span className="label-sm">Recorded commute</span>
            <p style={{ marginTop: '.5rem', color: 'var(--on-surface-variant)' }}>
              {commute.deviation_min == null ? 'No commute record' : `${commute.deviation_min > 0 ? '+' : ''}${commute.deviation_min} min deviation`}
            </p>
            <Link to="/commute" style={{ fontSize: '.72rem', color: 'var(--secondary-fixed)', textDecoration: 'underline' }}>
              Manage commute &amp; map
            </Link>
          </div>
          <div className="glass-panel" style={{ padding: '1rem' }}>
            <span className="label-sm">Academic workload</span>
            <p style={{ marginTop: '.5rem', color: 'var(--on-surface-variant)' }}>
              {workload.load_level || 'No schedule data'} · {workload.workload_score ?? 0}/100
            </p>
          </div>
        </div>

        {/* Overall Retention Scenario Index */}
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
                  {retentionScenario?.contributions?.[key] != null && ` → ${retentionScenario.contributions[key]} pts (weight ${Math.round((retentionScenario.weights?.[key] ?? 0) * 100)}%)`}
                </span>
              ))}
            </div>
          </div>
          {Object.keys(retentionScenario?.missing_components || {}).length > 0 && (
            <ul style={{ color: 'var(--text-muted)', fontSize: '.72rem', margin: '.6rem 0 0', paddingLeft: '1.1rem' }}>
              {Object.entries(retentionScenario.missing_components).map(([key, reason]) => (
                <li key={key}>Missing {key.replaceAll('_', ' ')}: {reason}</li>
              ))}
            </ul>
          )}
          {retentionScenario?.score_model_subjects?.length > 0 && (
            <small style={{ display: 'block', color: 'var(--text-muted)', marginTop: '.45rem' }}>
              Score context averages {retentionScenario.score_model_subjects.length} trained subject model{retentionScenario.score_model_subjects.length === 1 ? '' : 's'}.
            </small>
          )}
          {retentionScenario?.study_time_conflict && <p style={{ color: '#fbbf24', fontSize: '.78rem', marginBottom: 0 }}>The selected study hour overlaps a saved class.</p>}
          <p style={{ color: 'var(--text-muted)', fontSize: '.72rem', margin: '.8rem 0 0' }}>
            {retentionScenario?.warning || 'This experimental index combines available model and schedule context. It is not a measured delayed-quiz retention score.'}
          </p>
        </section>

        {/* Controls + Next-Quiz Score Forecast */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(290px, 100%), 1fr))', gap: '1.25rem', alignItems: 'start' }}>
          <section className="glass-panel" style={{ padding: '1.5rem' }}>
            <label className="label-sm" htmlFor="sim-subject">Subject</label>
            <select id="sim-subject" className="ghost-select" value={subject} onChange={e => setSubject(e.target.value)}>
              <option value="">{subjects.length ? 'Choose a subject' : 'No subjects recorded yet'}</option>
              {subjects.filter(s => s !== 'Sleep & Fatigue Check-in').map(s => {
                const status = (modelStatus?.next_quiz_score?.subjects || [])
                  .find(item => item.subject?.toLowerCase() === s.toLowerCase());
                const count = status?.training_samples ?? 0;
                return <option key={s} value={s}>{s} · {count}/{status?.minimum_samples ?? 10} linked quizzes</option>;
              })}
            </select>
            <small style={{ display: 'block', color: 'var(--text-muted)', marginTop: '.45rem' }}>
              Subjects come from your uploaded PDFs, study sessions, and quiz history. A PDF is not required to forecast a subject with logged quiz data.
            </small>
            <div style={{ display: 'grid', gap: '1.5rem', marginTop: '1.5rem' }}>
              <label>Planned study time: {String(hour).padStart(2, '0')}:00
                <input type="range" min="0" max="23" value={hour} onChange={e => setHour(Number(e.target.value))} /></label>
              <label>Planned duration: {duration} hours
                <input type="range" min=".5" max="5" step=".5" value={duration} onChange={e => setDuration(Number(e.target.value))} /></label>
              <label>Quiz difficulty: {difficulty}/5
                <input type="range" min="1" max="5" step="1" value={difficulty} onChange={e => setDifficulty(Number(e.target.value))} /></label>
              <label>Scenario one-way commute (minutes)
                <input className="ghost-input" type="number" min="0" max="600" step="5" value={commuteDuration}
                  placeholder="No recorded commute" onChange={e => setCommuteDuration(e.target.value)} />
                <small style={{ color: 'var(--text-muted)' }}>Starts from the latest saved trip when available. Counted twice per day (there and back). This changes the what-if only.</small>
              </label>
            </div>
          </section>

          <section className="glass-panel" style={{ padding: '1.5rem', textAlign: 'center' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.35rem' }}>
              <h2 style={{ fontSize: '1.05rem', margin: 0 }}>{subject || 'Choose a subject'}</h2>
              {result?.model_name && (
                <span style={{
                  fontSize: '0.68rem', padding: '0.2rem 0.55rem', borderRadius: 999,
                  background: 'rgba(191,205,143,0.12)', color: 'var(--secondary-fixed)',
                }}>
                  {result.model_name === 'Ridge' ? 'XGBoost' : result.model_name}{result.model_version ? ` · ${result.model_version}` : ''}
                </span>
              )}
            </div>

            {loading && <p style={{ color: 'var(--text-muted)' }}>Fitting model from recorded quiz attempts…</p>}
            {subject && subjectModelStatus && (
              <p style={{ color: 'var(--text-muted)', fontSize: '.76rem', margin: '.35rem 0' }}>
                {subjectModelStatus.training_samples}/{subjectModelStatus.minimum_samples} eligible linked immediate quizzes · {subjectModelStatus.samples_remaining} more needed to reach the training threshold
              </p>
            )}

            <div style={{ textAlign: 'center', padding: '1.25rem 0 1rem' }}>
              <div style={{
                display: 'inline-flex', alignItems: 'center', justifyContent: 'center', flexDirection: 'column',
                width: 175, height: 175, borderRadius: '50%',
                border: '5px solid ' + (score == null ? 'rgba(255,255,255,.08)' : '#dbe9b2'),
              }}>
                <strong style={{ fontSize: score == null ? '.9rem' : '2.7rem', color: 'var(--tertiary-fixed)' }}>
                  {score == null ? 'Not trained' : `${Math.round(score)}%`}
                </strong>
                <small style={{ color: 'var(--text-muted)' }}>Next quiz score</small>
                {score != null && interval && (
                  <span style={{
                    marginTop: '0.25rem', fontSize: '0.73rem', fontWeight: 600,
                    color: 'var(--secondary-fixed)',
                  }}>
                    80% range: {Math.round(interval.low)}% – {Math.round(interval.high)}%
                  </span>
                )}
              </div>
            </div>

            {score != null && interval && (
              <p style={{ color: 'var(--text-muted)', fontSize: '0.74rem', margin: '0 0 0.75rem' }}>
                80% prediction interval ({interval.low}% – {interval.high}%, ±{interval.half_width} pts) from chronological out-of-sample residuals.
              </p>
            )}

            {result?.status === 'insufficient_data' && (
              <p style={{ color: 'var(--on-surface-variant)' }}>
                {result.message} ({result.training_samples}/{result.minimum_samples})
              </p>
            )}

            {result?.status === 'model_error' && (
              <p role="alert" style={{ color: '#fbbf24' }}>
                {result.message} No forecast was saved; it will retry on your next request.
              </p>
            )}

            {result?.status === 'personalized_subject_model' && (
              <>
                <p style={{ color: 'var(--text-muted)', fontSize: '.8rem', margin: '0.25rem 0' }}>
                  {result.training_samples} linked attempts · Selected: <strong style={{ color: 'var(--on-surface-variant)' }}>{result.model_name === 'Ridge' ? 'XGBoost' : (result.model_name || 'XGBoost')}</strong>
                  {result.training_cutoff ? ` · Cutoff ${String(result.training_cutoff).slice(0, 10)}` : ''}
                </p>
                <small style={{ display: 'block', color: 'var(--text-muted)', marginTop: '.3rem' }}>
                  {result.calibration_applied
                    ? `Personal bias correction active: ${result.bias_correction > 0 ? '+' : ''}${result.bias_correction} points from ${result.calibration_samples} matched forecasts.`
                    : `${result.calibration_samples || 0}/${result.calibration_minimum || 5} matched forecasts before bias correction.`}
                </small>

                {/* Baseline comparison */}
                {evalMetrics && baselineMetrics && (
                  <div style={{
                    marginTop: '1rem', padding: '0.85rem', borderRadius: 10, textAlign: 'left',
                    background: 'rgba(17,20,14,0.55)', border: '1px solid rgba(255,255,255,0.08)',
                  }}>
                    <span className="label-sm" style={{ color: 'var(--tertiary-fixed)', marginBottom: '0.45rem' }}>
                      CHRONOLOGICAL BASELINE COMPARISON (MAE)
                    </span>
                    <div className="breakdown-row">
                      <span>{(result.model_name === 'Ridge' ? 'XGBoost' : result.model_name) || 'XGBoost'} MAE</span>
                      <strong style={{ color: 'var(--secondary-fixed)' }}>
                        {evalMetrics.mae == null ? '—' : `${evalMetrics.mae} pts`}
                      </strong>
                    </div>
                    <div className="breakdown-row">
                      <span>Last-score baseline MAE</span>
                      <span>{baselineMetrics.last_score?.mae == null ? '—' : `${baselineMetrics.last_score.mae} pts`}</span>
                    </div>
                    <div className="breakdown-row" style={{ borderBottom: 'none' }}>
                      <span>Topic-mean baseline MAE</span>
                      <span>{baselineMetrics.topic_mean?.mae == null ? '—' : `${baselineMetrics.topic_mean.mae} pts`}</span>
                    </div>
                  </div>
                )}

                <button type="button" className="secondary-button"
                  onClick={recordForecast} disabled={savingForecast || loading} style={{ marginTop: '.85rem' }}>
                  {savingForecast ? 'Saving forecast…' : 'Record this forecast for my next quiz'}
                </button>
              </>
            )}

            {forecastMessage && <p role="status" style={{ color: 'var(--on-surface-variant)', fontSize: '.82rem', marginTop: '0.5rem' }}>{forecastMessage}</p>}
            {savedForecast?.subject === subject && (
              <Link to="/quiz-setup" state={{ subject, scorePredictionId: savedForecast.id }} className="glow-button" style={{ display: 'inline-block', marginTop: '.5rem', textDecoration: 'none' }}>
                Build a quiz to compare with {Number(savedForecast.score).toFixed(1)}%
              </Link>
            )}
            {error && <p className="msg-error">{error}</p>}
            {!subject && <p style={{ color: 'var(--text-muted)' }}>Upload a course PDF to choose its classified subject.</p>}
          </section>
        </div>

        {/* SHAP / Feature Attribution Panel */}
        {result?.status === 'personalized_subject_model' && result?.feature_attributions?.length > 0 && (
          <section className="glass-panel" style={{ marginTop: '1.25rem', padding: '1.5rem' }}>
            <AttributionBars
              attributions={result.feature_attributions}
              method={result.attribution_method}
              note={result.explainability_note}
            />
          </section>
        )}

        {/* Delayed Retention Scenario Section */}
        <section className="glass-panel" style={{ marginTop: '1.25rem', padding: '1.5rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '1rem', marginBottom: '1rem' }}>
            <div>
              <span className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>DELAYED RETENTION SCENARIO</span>
              <h2 className="newsreader" style={{ fontSize: '1.45rem', margin: '0.25rem 0' }}>
                Long-Term Memory Recall Forecast
              </h2>
              <p style={{ color: 'var(--text-muted)', fontSize: '0.8rem', margin: 0 }}>
                Trained strictly on completed delayed retention quizzes ({subject || 'all subjects'}). Separate from immediate next-quiz prediction.
              </p>
            </div>
            <StatusBadge
              status={delayedResult?.status === 'delayed_retention_model' ? 'active' : 'insufficient_data'}
              label={delayedResult?.status === 'delayed_retention_model'
                ? `Active · ${delayedSamples} delayed attempts`
                : `${delayedSamples}/${delayedMinSamples} delayed quizzes`}
            />
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '1rem', alignItems: 'end', marginBottom: '1.15rem' }}>
            <div>
              <span className="label-sm" style={{ marginBottom: '0.45rem' }}>Delay Interval</span>
              <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap' }}>
                {DELAY_OPTIONS.map(days => (
                  <button
                    key={days}
                    type="button"
                    className={delayDays === days ? 'glow-button' : 'secondary-button'}
                    style={{ minHeight: 38, padding: '0.4rem 0.9rem', fontSize: '0.82rem' }}
                    onClick={() => setDelayDays(days)}
                  >
                    {days}d
                  </button>
                ))}
              </div>
            </div>
            <div style={{ minWidth: 200 }}>
              <label className="label-sm" htmlFor="delayed-initial-score" style={{ marginBottom: '0.35rem' }}>
                Initial Quiz Score % (optional)
              </label>
              <input
                id="delayed-initial-score"
                className="ghost-input"
                type="number"
                min="0"
                max="100"
                step="1"
                placeholder="Uses latest immediate score"
                value={delayedInitialScore}
                onChange={e => setDelayedInitialScore(e.target.value)}
                style={{ minHeight: 38, fontSize: '0.85rem' }}
              />
            </div>
          </div>

          {delayedLoading && <p style={{ color: 'var(--text-muted)', fontSize: '0.84rem' }}>Evaluating delayed retention model…</p>}
          {delayedError && <p className="msg-error">{delayedError}</p>}

          {!delayedLoading && delayedResult?.status === 'insufficient_data' && (
            <div style={{
              padding: '1.1rem 1.25rem', borderRadius: 12,
              background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.1)',
            }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.84rem', marginBottom: '0.5rem' }}>
                <strong style={{ color: 'var(--on-surface)' }}>Not enough delayed retention data yet</strong>
                <span style={{ color: 'var(--secondary-fixed)', fontWeight: 600 }}>
                  {delayedSamples} / {delayedMinSamples} completed delayed quizzes
                </span>
              </div>
              <div style={{ height: 8, borderRadius: 999, background: 'rgba(255,255,255,0.1)', overflow: 'hidden', marginBottom: '0.65rem' }}>
                <div style={{
                  width: `${Math.min(100, Math.round((delayedSamples / Math.max(1, delayedMinSamples)) * 100))}%`,
                  height: '100%', background: 'var(--secondary-fixed)', borderRadius: 999,
                }} />
              </div>
              <p style={{ color: 'var(--text-muted)', fontSize: '0.8rem', margin: 0 }}>
                {delayedResult.message || `Complete ${Math.max(0, delayedMinSamples - delayedSamples)} more delayed retention quiz(zes) to unlock personalized long-term retention forecasting.`}
                {' '}Schedule a delayed check from <Link to="/quiz-setup" style={{ color: 'var(--tertiary-fixed)', textDecoration: 'underline' }}>Study Tools</Link> or <Link to="/dashboard" style={{ color: 'var(--tertiary-fixed)', textDecoration: 'underline' }}>Dashboard</Link>.
              </p>
            </div>
          )}

          {!delayedLoading && delayedResult?.status === 'delayed_retention_model' && delayedScore != null && (
            <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr)', gap: '1.1rem' }}>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(210px, 100%), 1fr))', gap: '0.9rem' }}>
                <div style={{ padding: '1rem', borderRadius: 10, background: 'rgba(191,205,143,0.08)', border: '1px solid rgba(219,233,169,0.22)' }}>
                  <span className="label-sm">Forecast at Day {delayDays}</span>
                  <div style={{ fontSize: '2rem', fontWeight: 700, color: 'var(--secondary-fixed)', marginTop: '0.3rem', lineHeight: 1.1 }}>
                    {Number(delayedScore).toFixed(1)}%
                  </div>
                  {delayedInterval && (
                    <small style={{ color: 'var(--on-surface-variant)', display: 'block', marginTop: '0.25rem' }}>
                      80% interval: {delayedInterval.low}% – {delayedInterval.high}%
                    </small>
                  )}
                </div>

                <div style={{ padding: '1rem', borderRadius: 10, background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.08)' }}>
                  <span className="label-sm">Expected Retention Shift</span>
                  <div style={{ fontSize: '1.5rem', fontWeight: 700, color: 'var(--tertiary-fixed)', marginTop: '0.35rem', lineHeight: 1.1 }}>
                    {delayedResult.expected_retention_drop == null
                      ? '—'
                      : `${delayedResult.expected_retention_drop > 0 ? '-' : '+'}${Math.abs(delayedResult.expected_retention_drop).toFixed(1)} pts`}
                  </div>
                  <small style={{ color: 'var(--text-muted)', display: 'block', marginTop: '0.25rem' }}>
                    From initial score {delayedResult.scenario?.initial_score != null ? `${Math.round(delayedResult.scenario.initial_score)}%` : 'baseline'}
                  </small>
                </div>

                {delayedResult.evaluation_metrics && (
                  <div style={{ padding: '1rem', borderRadius: 10, background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.08)' }}>
                    <span className="label-sm">Model vs Baselines (MAE)</span>
                    <div style={{ fontSize: '0.8rem', marginTop: '0.4rem', display: 'grid', gap: '0.25rem' }}>
                      <div>Delayed model: <strong style={{ color: 'var(--secondary-fixed)' }}>{delayedResult.evaluation_metrics.mae ?? '—'} pts</strong></div>
                      <div style={{ color: 'var(--text-muted)' }}>Immediate-score baseline: {delayedResult.baseline_metrics?.immediate_score?.mae ?? '—'} pts</div>
                      <div style={{ color: 'var(--text-muted)' }}>Delayed-mean baseline: {delayedResult.baseline_metrics?.delayed_mean?.mae ?? '—'} pts</div>
                    </div>
                  </div>
                )}
              </div>

              {delayedResult.interval_curve?.length > 0 && (
                <div>
                  <span className="label-sm" style={{ marginBottom: '0.45rem' }}>RETENTION CURVE ACROSS DELAY INTERVALS</span>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(120px, 100%), 1fr))', gap: '0.6rem' }}>
                    {delayedResult.interval_curve.map(pt => (
                      <button
                        key={pt.interval_days}
                        type="button"
                        onClick={() => setDelayDays(pt.interval_days)}
                        style={{
                          padding: '0.65rem 0.75rem', borderRadius: 8, textAlign: 'left',
                          background: pt.interval_days === delayDays ? 'rgba(191,205,143,0.16)' : 'rgba(255,255,255,0.03)',
                          border: pt.interval_days === delayDays ? '1px solid rgba(219,233,169,0.45)' : '1px solid rgba(255,255,255,0.08)',
                        }}
                      >
                        <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Day {pt.interval_days}</div>
                        <div style={{ fontSize: '1.15rem', fontWeight: 700, color: 'var(--on-surface)' }}>{pt.predicted_score}%</div>
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {delayedResult.feature_attributions?.length > 0 && (
                <AttributionBars
                  attributions={delayedResult.feature_attributions}
                  method={delayedResult.attribution_method}
                  note={delayedResult.explainability_note}
                />
              )}
            </div>
          )}
        </section>

        {chart && (
          <section className="glass-panel" style={{ marginTop: '1.25rem', padding: '1.5rem' }}>
            <h2 style={{ fontSize: '1rem', marginBottom: '1rem' }}>Model estimate by study hour</h2>
            <Line data={chart} options={{
              responsive: true,
              plugins: { legend: { display: false } },
              scales: { y: { min: 0, max: 100, ticks: { callback: value => value + '%' } } },
            }} />
          </section>
        )}

        {subject && (
          <section className="glass-panel" style={{ marginTop: '1.25rem', padding: '1.5rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: '1rem', flexWrap: 'wrap' }}>
              <div>
                <span className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>CLOSED SCORE LOOP</span>
                <h2 style={{ fontSize: '1.1rem', marginTop: '.35rem' }}>Forecasts and actual quiz results · {subject}</h2>
              </div>
              <div style={{ color: 'var(--text-muted)', fontSize: '.78rem' }}>
                {forecastHistory.metrics?.resolved_count || 0} matched · MAE {forecastHistory.metrics?.mae == null ? '—' : `${forecastHistory.metrics.mae} pts`}
                {forecastHistory.metrics?.mean_error != null && ` · signed error ${forecastHistory.metrics.mean_error > 0 ? '+' : ''}${forecastHistory.metrics.mean_error} pts`}
              </div>
            </div>
            <p style={{ color: 'var(--text-muted)', fontSize: '.76rem' }}>
              Positive signed error means the model predicted higher than the actual score. After {result?.calibration_minimum || 5} matched forecasts, the model applies this student&apos;s mean residual as a subject-specific bias correction.
            </p>
            {forecastHistory.predictions?.length ? (
              <div style={{ display: 'grid', gap: '.5rem', marginTop: '.75rem' }}>
                {forecastHistory.predictions.slice(0, 8).map(item => (
                  <div key={item.id} style={{ display: 'flex', justifyContent: 'space-between', gap: '1rem', flexWrap: 'wrap', padding: '.65rem .8rem', borderRadius: 8, background: 'rgba(255,255,255,.035)' }}>
                    <span style={{ color: 'var(--on-surface-variant)', fontSize: '.82rem' }}>#{item.id} · predicted {Number(item.predicted_score).toFixed(1)}% · {item.created_at}</span>
                    <span style={{ color: 'var(--text-muted)', fontSize: '.82rem' }}>
                      {item.actual_score == null ? 'Waiting for a quiz result' : `actual ${Number(item.actual_score).toFixed(1)}% · error ${item.prediction_error > 0 ? '+' : ''}${Number(item.prediction_error).toFixed(1)} pts`}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p style={{ color: 'var(--text-muted)', fontSize: '.82rem', marginTop: '.75rem' }}>Record a forecast to compare it with a later quiz result.</p>
            )}
          </section>
        )}

        <p style={{ color: 'var(--text-muted)', fontSize: '.76rem', marginTop: '1.25rem' }}>
          Scenario controls are subject, planned study hour, duration, and quiz difficulty. The model also uses each linked attempt&apos;s
          recorded sleep duration, fatigue-derived readiness when available, academic workload, commute deviation, and prior average
          quiz score for this subject. Missing values are imputed from this student&apos;s training records. At least 10 eligible linked attempts are required for this subject.
        </p>
      </main>
    </div>
  );
}

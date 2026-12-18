import { useEffect, useState, useRef } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import {
  getDashboardStats,
  getDashboardMeta,
  getAcademicEvents,
  getModelStatus,
  uploadSyllabus,
  listSyllabuses,
  deleteSingleSyllabus,
  getSyllabusUploadJob,
  confirmSyllabusSubject,
  listSavedSummaries,
  deleteSavedSummary,
} from '../api';
import {
  Chart as ChartJS,
  CategoryScale, LinearScale, PointElement, LineElement,
  Title, Tooltip, Legend, Filler,
} from 'chart.js';
import { Line } from 'react-chartjs-2';
import NoiseOverlay from '../components/NoiseOverlay';
import LoadingSpinner from '../components/LoadingSpinner';
import DelayedQuizPanel from '../components/DelayedQuizPanel';
import PendingTasksPanel from '../components/PendingTasksPanel';

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Title, Tooltip, Legend, Filler);

export default function DashboardPage() {
  const { user } = useAuth();
  const [meta, setMeta]           = useState(null);
  const [planView, setPlanView]   = useState('today');
  const [modelStatus, setModelStatus] = useState(null);
  const [chartData, setChartData] = useState(null);
  const [syllabuses, setSyllabuses] = useState([]);
  const [uploading, setUploading]   = useState(false);
  const [uploadMsg, setUploadMsg]   = useState('');
  const [uploadState, setUploadState] = useState(null);
  const [dragOver, setDragOver] = useState(false);
  const [deleteStatus, setDeleteStatus] = useState(null);
  const [savedSummaries, setSavedSummaries] = useState([]);
  const [subjectPrompt, setSubjectPrompt] = useState(null);
  const [subjectEdit, setSubjectEdit] = useState('');
  const subjectResolver = useRef(null);
  const [loading, setLoading]       = useState(true);
  const [academicEvents, setAcademicEvents] = useState([]);
  
  const syllabusInputRef = useRef(null);

  const planParams = (view) => {
    if (view === 'week') return { window_days: 7 };
    if (view !== 'tomorrow') return {};
    // shortcut: browser's local date; assumes browser and server share a timezone, as in local use
    const d = new Date();
    d.setDate(d.getDate() + 1);
    const pad = (n) => String(n).padStart(2, '0');
    return { date: `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` };
  };

  const changePlanView = (view) => {
    setPlanView(view);
    getDashboardMeta(planParams(view))
      .then((res) => setMeta(res.data))
      .catch((err) => console.error('Error loading plan view:', err));
  };

  const fetchDashboardData = () => {
    return Promise.all([
      getDashboardStats(),
      getDashboardMeta(planParams(planView)),
      getAcademicEvents().catch(() => ({ data: { events: [] } })),
      listSyllabuses(),
      listSavedSummaries(),
      getModelStatus().catch(() => ({ data: null })),
    ])
      .then(([statsRes, metaRes, acadRes, sylRes, summariesRes, modelRes]) => {
        setAcademicEvents(acadRes?.data?.events || []);
        setChartData({
          labels: statsRes.data.labels,
          datasets: [{
            label: 'Quiz score (%)',
            data: statsRes.data.scores,
            borderColor: '#b4915a',
            backgroundColor: 'rgba(180, 145, 90, 0.12)',
            borderWidth: 3,
            pointBackgroundColor: '#f4dfcb',
            pointBorderColor: '#11140e',
            pointBorderWidth: 2,
            pointRadius: 5,
            fill: true,
            tension: 0.4,
          }],
        });
        setMeta(metaRes.data);
        setSyllabuses(sylRes.data.syllabuses || []);
        setSavedSummaries(summariesRes.data.summaries || []);
        setModelStatus(modelRes?.data || null);
      })
      .catch((err) => console.error("Error loading dashboard data:", err))
      .finally(() => setLoading(false));
  };

  const handleDeletePdf = async file => {
    setDeleteStatus({ filename: file.filename, state: 'deleting', message: '' });
    try {
      const response = await deleteSingleSyllabus(file.filename);
      await fetchDashboardData();
      setDeleteStatus({ filename: file.filename, state: 'success', message: response.data.message || 'PDF deleted.' });
      setTimeout(() => setDeleteStatus(current => current?.filename === file.filename ? null : current), 4000);
    } catch (err) {
      setDeleteStatus({ filename: file.filename, state: 'error',
        message: err?.response?.data?.error || 'Could not delete this PDF. Check that the backend is running, then retry.' });
    }
  };

  const answerSubjectPrompt = value => {
    subjectResolver.current?.(value);
    subjectResolver.current = null;
    setSubjectPrompt(null);
  };

  const handleDeleteSummary = async id => {
    try {
      await deleteSavedSummary(id);
      setSavedSummaries(items => items.filter(item => item.id !== id));
    } catch (err) {
      setUploadMsg(err?.response?.data?.error || 'Could not delete this summary.');
    }
  };

  useEffect(() => {
    fetchDashboardData();
  }, []);

  const handleSyllabusUpload = async (fileList) => {
    const files = Array.from(fileList || []).filter(file => file.name.toLowerCase().endsWith('.pdf'));
    if (!files.length) {
      setUploadMsg('Choose or drop a PDF file.');
      return;
    }
    setUploading(true);
    setUploadMsg('');
    try {
      for (let index = 0; index < files.length; index++) {
        const file = files[index];
        const response = await uploadSyllabus(file);
        const jobId = response.data.job_id;
        if (!jobId) throw new Error('The server did not start the PDF processing job.');
        let job = response.data;
        let folderRefreshed = false;
        setUploadState({ ...job, fileName: file.name, fileIndex: index + 1, totalFiles: files.length });
        while (job.status === 'processing') {
          await new Promise(resolve => setTimeout(resolve, 900));
          const status = await getSyllabusUploadJob(jobId);
          job = status.data;
          setUploadState({ ...job, fileName: file.name, fileIndex: index + 1, totalFiles: files.length });
          if (job.status === 'awaiting_subject') {
            setSubjectEdit(job.suggested_subject || '');
            const chosenSubject = await new Promise(resolve => {
              subjectResolver.current = resolve;
              setSubjectPrompt({ jobId, suggested: job.suggested_subject || '', fileName: file.name });
            });
            await confirmSyllabusSubject(jobId, chosenSubject || '', chosenSubject ? 'confirm' : 'cancel');
            if (!chosenSubject) {
              job = { ...job, status: 'cancelled' };
              break;
            }
            job = { ...job, status: 'processing', stage: `Using subject folder: ${chosenSubject}`, subject: chosenSubject };
            setUploadState({ ...job, fileName: file.name, fileIndex: index + 1, totalFiles: files.length });
            continue;
          }
          if (job.subject && !folderRefreshed) {
            fetchDashboardData();
            folderRefreshed = true;
          }
        }
        if (job.status === 'cancelled') {
          setUploadMsg(`Cancelled ${file.name}.`);
          continue;
        }
        if (job.status !== 'completed') throw new Error(job.error || `Could not process ${file.name}.`);
        setUploadMsg(`${file.name} → ${job.subject} folder (${job.chunk_count} indexed chunks).`);
        fetchDashboardData();
      }
    } catch (err) {
      setUploadMsg(err?.response?.data?.error || err.message || 'Failed to upload study material.');
    } finally {
      setUploading(false);
      setUploadState(null);
      fetchDashboardData();
    }
  };

  const handleSyllabusInput = event => {
    handleSyllabusUpload(event.target.files);
    event.target.value = '';
  };

  const subjectFolders = syllabuses.reduce((folders, file) => {
    const name = file.subject || 'Subject pending';
    (folders[name] ||= []).push(file);
    return folders;
  }, {});

  if (loading) {
    return (
      <div className="page-container ambient-bg flex items-center justify-center min-h-screen">
        <LoadingSpinner />
      </div>
    );
  }

  const {
    best_time,
    log_count,
    fatigue_estimate,
    workload_metrics,
    commute_status,
    recommended_windows,
  } = meta || {};

  const availableSubjects = Object.keys(subjectFolders).filter(name => name && name !== 'Subject pending' && name !== 'Unclassified');
  const topWindow = recommended_windows?.[0] || null;
  const isModelRanked = topWindow?.ranking_mode === 'model_ranked';
  const rankedSubject = topWindow?.ranked_subject || null;
  const pendingTaskCount = workload_metrics?.confirmed_pending_task_count ?? 0;
  const pendingEffortHours = workload_metrics?.estimated_pending_effort_hours;

  const modelsObj = modelStatus?.models || modelStatus || {};
  const scoreModelInfo = modelsObj.next_quiz_score || modelsObj.score || null;
  const delayedModelInfo = modelsObj.delayed_retention || null;
  const fatigueModelInfo = modelsObj.fatigue || null;
  const formatModelLabel = (info, fallback) => {
    if (!info) return fallback;
    if (info.status_label) return info.status_label;
    if (info.label) return info.label;
    const statusMap = {
      active: 'Personal model active',
      pretrained_shared: 'Shared pretrained model',
      insufficient_data: 'Not enough labeled data',
      unavailable: 'Model unavailable',
      failed: 'Model unavailable',
    };
    return statusMap[info.status] || info.status || fallback;
  };

  return (
    <div className="page-container ambient-bg">
      <NoiseOverlay />
      <main className="page-main">

        {/* ── Welcome Header ── */}
        <div style={{ marginBottom: '2rem' }}>
          <div className="glass-panel" style={{ borderRadius: 'var(--radius-lg)', padding: '1rem 1.5rem', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '1rem' }}>
            <div>
              <p style={{ fontFamily: 'Newsreader, serif', fontSize: '1.25rem', fontStyle: 'italic', color: 'var(--tertiary-fixed)', margin: 0 }}>
                Welcome back, {user?.student_id || meta?.student_id || 'Student'}
              </p>
              {modelStatus && (
                <p style={{ fontSize: '0.72rem', color: 'var(--text-muted)', margin: '0.2rem 0 0' }}>
                  Score model: <strong style={{ color: 'var(--secondary-fixed)' }}>{formatModelLabel(scoreModelInfo, 'Checking')}</strong>
                  {' · '}Delayed retention: <strong style={{ color: 'var(--on-surface-variant)' }}>{formatModelLabel(delayedModelInfo, 'Not enough labeled data')}</strong>
                  {' · '}Fatigue: <strong style={{ color: 'var(--on-surface-variant)' }}>{formatModelLabel(fatigueModelInfo, 'Shared pretrained model')}</strong>
                </p>
              )}
            </div>
            <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap', alignItems: 'center' }}>
              <Link to="/timetable" className="glow-button" style={{ padding: '0.45rem 1rem', fontSize: '0.8rem', textDecoration: 'none' }}>
                + Upload / Edit Timetable
              </Link>
              <Link to="/settings" className="secondary-button" style={{ padding: '0.45rem 0.95rem', fontSize: '0.8rem', textDecoration: 'none' }}>
                Settings &amp; Privacy
              </Link>
            </div>
          </div>
          {uploadMsg && (
            <p style={{ fontSize: '0.85rem', color: /failed|could not|error|choose/i.test(uploadMsg) ? '#f87171' : '#4ade80', marginTop: '0.5rem', textAlign: 'right' }}>{uploadMsg}</p>
          )}
        </div>

        <div className="grid-12">

          {/* ── 1. Hero: Recommended Study Window (PRD Section 6.11) ── */}
          <div className="col-8 glass-panel card" style={{ position: 'relative', overflow: 'hidden' }}>
            <div style={{
              position: 'absolute', top: 0, right: 0, width: '16rem', height: '16rem',
              background: 'rgba(180,145,90,0.15)', borderRadius: '50%', filter: 'blur(70px)',
              transform: 'translate(25%, -25%)',
            }} />
            
            <span className="label-sm" style={{ color: 'var(--tertiary-fixed)', display: 'block', marginBottom: '0.5rem' }}>
              SCHEDULE-BASED STUDY WINDOWS
            </span>
            <h2 style={{
              fontFamily: 'Newsreader, serif', fontSize: 'clamp(1.75rem, 2.5vw, 2.5rem)',
              color: 'var(--primary)', marginBottom: '1.25rem', lineHeight: 1.3,
            }}>
              {planView === 'tomorrow' ? 'Tomorrow’s first' : 'Your next'} conflict-free study window is{' '}
              <span style={{ color: 'var(--tertiary-fixed)', borderBottom: '2px dashed var(--tertiary-fixed)' }}>
                {best_time || 'unavailable'}
              </span>
            </h2>

            {/* Context indicators: fatigue estimate, commute, and workload */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(180px, 100%), 1fr))', gap: '1.25rem', marginTop: '1.5rem' }}>
              <div style={{ background: 'rgba(255,255,255,0.03)', padding: '0.85rem 1rem', borderRadius: 8 }}>
                <span style={{ fontSize: '0.72rem', textTransform: 'uppercase', color: 'var(--text-muted)' }}>Wearable fatigue estimate</span>
                <p style={{ margin: '0.25rem 0 0', fontWeight: 600, color: 'var(--text-primary)', fontSize: '1rem' }}>
                  {fatigue_estimate?.fatigue_label || 'No fatigue estimate yet'}
                </p>
                <span style={{ fontSize: '0.7rem', color: '#4ade80' }}>
                  {fatigue_estimate?.message || 'Wearable sync is not connected. Optional manual sleep duration is available.'}
                  {` · ${fatigue_estimate?.features_directly_observed ?? fatigue_estimate?.features_available ?? 0}/${fatigue_estimate?.features_total || 16} directly observed`}
                  {fatigue_estimate?.features_inferred_from_history ? ` · ${fatigue_estimate.features_inferred_from_history} inferred from your history` : ''}
                  {fatigue_estimate?.features_remaining_median_imputed ? ` · ${fatigue_estimate.features_remaining_median_imputed} median-imputed` : ''}
                </span>
              </div>

              <div style={{ background: 'rgba(255,255,255,0.03)', padding: '0.85rem 1rem', borderRadius: 8, display: 'flex', flexDirection: 'column', justifyContent: 'space-between', gap: '0.45rem' }}>
                <div>
                  <span style={{ fontSize: '0.72rem', textTransform: 'uppercase', color: 'var(--text-muted)' }}>Commute Context</span>
                  <p style={{ margin: '0.25rem 0 0', fontWeight: 600, color: 'var(--text-primary)', fontSize: '1rem' }}>
                    {commute_status?.deviation_min != null ? `${commute_status.deviation_min > 0 ? '+' : ''}${commute_status.deviation_min} min deviation` : 'No commute record'}
                  </p>
                  <span style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>
                    {commute_status?.actual_duration_min != null ? `Actual: ${commute_status.actual_duration_min}m (expected: ${commute_status.expected_duration_min}m)` : 'Add commute records to personalize this context'}
                  </span>
                </div>
                <Link to="/commute" style={{ fontSize: '0.74rem', color: 'var(--secondary-fixed)', fontWeight: 600, textDecoration: 'underline', textUnderlineOffset: 3 }}>
                  Manage commute &amp; map →
                </Link>
              </div>

              <div style={{ background: 'rgba(255,255,255,0.03)', padding: '0.85rem 1rem', borderRadius: 8 }}>
                <span style={{ fontSize: '0.72rem', textTransform: 'uppercase', color: 'var(--text-muted)' }}>Academic Workload</span>
                <p style={{ margin: '0.25rem 0 0', fontWeight: 600, color: 'var(--text-primary)', fontSize: '1rem' }}>
                  {workload_metrics?.load_level || 'No schedule data'} ({workload_metrics?.workload_score ?? 0} / 100)
                </p>
                <span style={{ fontSize: '0.7rem', color: 'var(--text-muted)', display: 'block' }}>
                  {workload_metrics?.class_hours_day ?? 0}h Classes · {workload_metrics?.scheduled_free_hours_day ?? 0}h {workload_metrics?.commute_included_in_free_hours ? 'Free after commute' : 'Free before commute'}
                </span>
                {pendingTaskCount > 0 && (
                  <span style={{ fontSize: '0.7rem', color: 'var(--secondary-fixed)', display: 'block', marginTop: '0.25rem' }}>
                    {pendingTaskCount} pending task{pendingTaskCount === 1 ? '' : 's'}
                    {pendingEffortHours != null ? ` · ${pendingEffortHours}h est. effort` : ''}
                  </span>
                )}
              </div>
            </div>

            {/* Model & Data Freshness Footer */}
            <div style={{
              marginTop: '1.25rem', paddingTop: '0.85rem', borderTop: '1px solid rgba(255,255,255,0.07)',
              display: 'flex', flexWrap: 'wrap', gap: '0.75rem 1.25rem', alignItems: 'center', fontSize: '0.73rem', color: 'var(--text-muted)',
            }}>
              <span>
                Data freshness: <strong style={{ color: 'var(--on-surface-variant)' }}>{log_count || 0} study logs</strong>
                {commute_status?.recorded_at ? ` · Commute updated ${commute_status.recorded_at}` : ''}
                {(scoreModelInfo?.latest_run?.training_cutoff || scoreModelInfo?.training_cutoff)
                  ? ` · Score model trained ${String(scoreModelInfo?.latest_run?.training_cutoff || scoreModelInfo?.training_cutoff).slice(0, 10)}`
                  : ''}
              </span>
              {scoreModelInfo?.version && (
                <span>
                  Version: <strong style={{ color: 'var(--secondary-fixed)' }}>{scoreModelInfo.version}</strong>
                </span>
              )}
              <Link to="/simulator" style={{ marginLeft: 'auto', color: 'var(--tertiary-fixed)', fontWeight: 600 }}>
                Inspect models in Simulator →
              </Link>
            </div>
          </div>

          {/* ── 2. Candidate Free Windows ── */}
          <div className="col-4 glass-panel card" style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.5rem' }}>
                <span className="material-symbols-outlined" style={{ color: 'var(--tertiary)', fontSize: '1.5rem' }}>schedule</span>
                <span style={{
                  fontSize: '0.68rem', fontWeight: 600, letterSpacing: '0.04em',
                  padding: '0.2rem 0.55rem', borderRadius: 999,
                  background: isModelRanked ? 'rgba(191,205,143,0.16)' : 'rgba(255,255,255,0.06)',
                  border: isModelRanked ? '1px solid rgba(219,233,169,0.34)' : '1px solid rgba(255,255,255,0.14)',
                  color: isModelRanked ? 'var(--secondary-fixed)' : 'var(--on-surface-variant)',
                }}>
                  {isModelRanked
                    ? `Model-ranked${rankedSubject ? ` · ${rankedSubject}` : ''}`
                    : 'Availability fallback'}
                </span>
              </div>
              <h3 style={{ fontFamily: 'Newsreader, serif', fontSize: '1.35rem', color: 'var(--primary)', marginTop: '0.5rem' }}>
                {isModelRanked ? 'Ranked Study Windows' : 'Free Study Windows'}
              </h3>
              <p style={{ color: 'var(--on-surface-variant)', fontSize: '0.8rem', marginTop: '0.25rem' }}>
                {isModelRanked
                  ? `Ordered by personalized ${rankedSubject || 'subject'} score estimates (non-causal model pattern) around confirmed classes and saved commute.`
                  : 'Listed in time order around confirmed academic events and, on class days, your saved commute. Complete 10+ linked quizzes in a subject to enable model ranking.'}
              </p>
              <div role="group" aria-label="Planning range" style={{ display: 'flex', gap: '0.4rem', marginTop: '0.6rem', flexWrap: 'wrap' }}>
                {[['today', 'Today'], ['tomorrow', 'Tomorrow'], ['week', 'Next 7 days']].map(([key, label]) => (
                  <button key={key} type="button" aria-pressed={planView === key}
                    className={planView === key ? 'glow-button' : 'secondary-button'}
                    style={{ padding: '0.3rem 0.7rem', fontSize: '0.75rem' }}
                    onClick={() => changePlanView(key)}>
                    {label}
                  </button>
                ))}
              </div>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem', marginTop: '1rem' }}>
              {recommended_windows && recommended_windows.length > 0 ? (
                recommended_windows.map((w, idx) => {
                  const windowRanked = w.ranking_mode === 'model_ranked' && w.predicted_score != null;
                  return (
                    <div key={idx} style={{
                      display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.65rem',
                      padding: '0.55rem 0.75rem', background: 'rgba(255,255,255,0.04)', borderRadius: 6,
                      borderLeft: idx === 0 ? '3px solid var(--secondary-fixed)' : '3px solid rgba(255,255,255,0.1)',
                    }}>
                      <div style={{ minWidth: 0 }}>
                        <span style={{ fontWeight: 600, fontSize: '0.88rem', display: 'block' }}>
                          {planView === 'week' && w.date ? `${new Date(`${w.date}T00:00`).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })} · ` : ''}
                          {w.start_time} - {w.end_time}
                        </span>

                      </div>
                      <div style={{ flexShrink: 0, textAlign: 'right' }}>
                        {windowRanked ? (
                          <>
                            <span style={{
                              display: 'inline-block', fontSize: '0.74rem', fontWeight: 700,
                              color: 'var(--secondary-fixed)',
                              background: 'rgba(191,205,143,0.14)', border: '1px solid rgba(219,233,169,0.28)',
                              padding: '0.15rem 0.48rem', borderRadius: 999,
                            }}>
                              {Math.round(w.predicted_score)}% est.
                            </span>
                            {w.prediction_interval && (
                              <span style={{ display: 'block', fontSize: '0.64rem', color: 'var(--text-muted)', marginTop: '0.15rem' }}>
                                {Math.round(w.prediction_interval.low)}–{Math.round(w.prediction_interval.high)}%
                              </span>
                            )}
                          </>
                        ) : (
                          <span style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>Open</span>
                        )}
                      </div>
                    </div>
                  );
                })
              ) : (
                <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>No candidate windows available.</p>
              )}
            </div>

            <div style={{ marginTop: '1rem', borderTop: '1px solid rgba(255,255,255,0.06)', paddingTop: '0.75rem' }}>
              <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)', display: 'block' }}>
                {log_count || 0} study sessions recorded
                {isModelRanked && topWindow?.ranking_note ? ` · ${topWindow.ranking_note}` : ''}
              </span>
            </div>
          </div>

          {/* ── 2b. Academic Calendar & Busy Days ── */}
          {(() => {
            const todayIso = new Date().toISOString().slice(0, 10);
            const calendarEvents = academicEvents
              .filter(ev => ev.event_date && ev.event_date >= todayIso && ev.event_type !== 'class')
              .sort((a, b) => String(a.event_date).localeCompare(String(b.event_date)));
            const dayCounts = {};
            academicEvents.forEach(ev => {
              if (ev.event_date && ev.event_date >= todayIso) {
                dayCounts[ev.event_date] = (dayCounts[ev.event_date] || 0) + 1;
              }
            });
            const busiestDay = Object.entries(dayCounts).sort((a, b) => b[1] - a[1])[0] || null;
            return (
              <div className="col-12">
                <section className="glass-panel" style={{ borderRadius: 'var(--radius-xl)', padding: '1.5rem 2rem' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem', marginBottom: '0.85rem' }}>
                    <div>
                      <span className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>ACADEMIC CALENDAR</span>
                      <h2 style={{ fontFamily: 'Newsreader, serif', fontSize: '1.35rem', margin: '0.2rem 0 0' }}>
                        Upcoming Events &amp; Busy Days
                      </h2>
                    </div>
                    {busiestDay && (
                      <span className="tag-badge" style={{ background: 'rgba(255,183,77,0.12)', color: 'var(--tertiary-fixed)' }}>
                        Busiest day: {busiestDay[0]} ({busiestDay[1]} events)
                      </span>
                    )}
                  </div>
                  {calendarEvents.length > 0 ? (
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '0.75rem' }}>
                      {calendarEvents.slice(0, 6).map(ev => (
                        <div key={ev.id} style={{ padding: '0.75rem 1rem', borderRadius: 10, background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.08)' }}>
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem' }}>
                            <strong style={{ fontSize: '0.88rem' }}>{ev.title}</strong>
                            <span style={{ fontSize: '0.7rem', color: 'var(--secondary-fixed)', textTransform: 'uppercase' }}>{ev.event_type}</span>
                          </div>
                          <span style={{ display: 'block', fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.25rem' }}>
                            {ev.event_date}{ev.start_time ? ` · ${ev.start_time}${ev.end_time ? `–${ev.end_time}` : ''}` : ''}
                          </span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p style={{ fontSize: '0.84rem', color: 'var(--text-muted)', margin: 0 }}>
                      No upcoming academic calendar events found. Upload and confirm your academic calendar in Timetable to factor exams and holidays into your study windows.
                    </p>
                  )}
                </section>
              </div>
            );
          })()}

          {/* ── 2b. Delayed Retention Quizzes & Pending Tasks ── */}
          <div className="col-12">
            <DelayedQuizPanel compact subjects={availableSubjects} defaultSubject={availableSubjects[0] || ''} />
          </div>
          <div className="col-12">
            <PendingTasksPanel compact onChanged={fetchDashboardData} />
          </div>

          {/* ── 3. Quiz score history ── */}
          <div className="col-8 glass-panel card">
            <h3 style={{ fontFamily: 'Newsreader, serif', fontSize: '1.35rem', color: 'var(--primary)', marginBottom: '0.25rem' }}>
              Quiz Score History
            </h3>
            <p style={{ color: 'var(--text-muted)', fontSize: '0.8rem', marginBottom: '1.25rem' }}>
              Recorded outcomes from your recent quiz attempts.
            </p>
            {chartData && (
              <div style={{ height: 260 }}>
                <Line 
                  data={chartData} 
                  options={{
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { display: false } },
                    scales: {
                      y: { min: 0, max: 100, ticks: { callback: v => `${v}%`, color: 'rgba(255,255,255,0.4)' }, grid: { color: 'rgba(255,255,255,0.05)' } },
                      x: { ticks: { color: 'rgba(255,255,255,0.4)' }, grid: { color: 'rgba(255,255,255,0.05)' } }
                    }
                  }} 
                />
              </div>
            )}
          </div>

          {/* ── 4. Study Workspace & Syllabuses (PRD Section 6.6) ── */}
          <div className="col-4 glass-panel card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem' }}>
              <h3 style={{ fontFamily: 'Newsreader, serif', fontSize: '1.35rem', color: 'var(--primary)' }}>Study Workspace</h3>
              <button
                onClick={() => syllabusInputRef.current?.click()} 
                disabled={uploading}
                style={{ background: 'transparent', border: '1px solid rgba(255,255,255,0.2)', color: 'var(--text-primary)', borderRadius: 4, padding: '0.25rem 0.6rem', fontSize: '0.75rem', cursor: 'pointer' }}
              >
                {uploading ? 'Processing…' : '+ Add PDF'}
              </button>
              <input type="file" ref={syllabusInputRef} style={{ display: 'none' }} accept=".pdf,application/pdf" multiple onChange={handleSyllabusInput} />
            </div>
            <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '1rem' }}>
              Drop text-based or scanned (OCR) course PDFs here. CogniSync extracts text, classifies each document, creates its subject folder, and saves its searchable chunks.
            </p>

            <div
              role="button"
              tabIndex={0}
              aria-label="Upload course PDF files"
              onClick={() => { if (!uploading) syllabusInputRef.current?.click(); }}
              onKeyDown={event => {
                if (!uploading && (event.key === 'Enter' || event.key === ' ')) {
                  event.preventDefault();
                  syllabusInputRef.current?.click();
                }
              }}
              onDragOver={event => { event.preventDefault(); setDragOver(true); }}
              onDragLeave={() => setDragOver(false)}
              onDrop={event => { event.preventDefault(); setDragOver(false); handleSyllabusUpload(event.dataTransfer.files); }}
              style={{ border: `1px dashed ${dragOver ? 'var(--accent)' : 'rgba(255,255,255,0.24)'}`, borderRadius: 10,
                background: dragOver ? 'rgba(180,145,90,0.12)' : 'rgba(255,255,255,0.025)', padding: '1rem',
                textAlign: 'center', marginBottom: '1rem', transition: 'all .18s ease',
                cursor: uploading ? 'wait' : 'pointer' }}
            >
              <span className="material-symbols-outlined" style={{ color: 'var(--accent)', fontSize: '1.7rem' }}>drive_folder_upload</span>
              <div style={{ fontSize: '.78rem', color: 'var(--text-primary)' }}>Click or drag and drop PDF files</div>
              <div style={{ fontSize: '.68rem', color: 'var(--text-muted)', marginTop: '.2rem' }}>Text-based or scanned (OCR) PDFs supported</div>
            </div>

            {uploadMsg && (
              <p role="status" style={{ fontSize: '0.78rem', marginBottom: '0.85rem', color: /failed|could not|error|choose|cancel/i.test(uploadMsg) ? '#f87171' : '#4ade80' }}>
                {uploadMsg}
              </p>
            )}

            {uploadState && <div aria-live="polite" style={{ marginBottom: '1rem', padding: '.8rem', borderRadius: 8, background: 'rgba(255,255,255,0.04)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: '.5rem', fontSize: '.72rem' }}>
                <span>{uploadState.fileIndex}/{uploadState.totalFiles} · {uploadState.fileName}</span>
                <span>{Math.round((uploadState.progress || 0) * 100)}%</span>
              </div>
              <div style={{ height: 4, borderRadius: 5, background: 'rgba(255,255,255,.12)', margin: '.5rem 0' }}>
                <div style={{ width: `${Math.round((uploadState.progress || 0) * 100)}%`, height: '100%', borderRadius: 5, background: 'var(--accent)', transition: 'width .25s ease' }} />
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '.35rem', fontSize: '.7rem', color: 'var(--text-muted)' }}>
                <span className="material-symbols-outlined upload-spinner" style={{ fontSize: '.9rem' }}>progress_activity</span>
                {uploadState.stage}
              </div>
            </div>}

            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem', maxHeight: 340, overflowY: 'auto' }}>
              {Object.keys(subjectFolders).length ? Object.entries(subjectFolders).map(([subject, files]) => (
                <details key={subject} open style={{ border: '1px solid rgba(255,255,255,0.09)', borderRadius: 8, background: 'rgba(255,255,255,0.025)' }}>
                  <summary style={{ display: 'flex', alignItems: 'center', gap: '.45rem', cursor: 'pointer', padding: '.65rem .75rem', fontSize: '.82rem', fontWeight: 600, color: 'var(--accent)' }}>
                    <span className="material-symbols-outlined" style={{ fontSize: '1.1rem' }}>folder</span>
                    {subject}<span style={{ marginLeft: 'auto', fontSize: '.68rem', color: 'var(--text-muted)' }}>{files.length} PDF{files.length === 1 ? '' : 's'}</span>
                  </summary>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '.3rem', padding: '0 .6rem .6rem' }}>
                    {files.map(file => <div key={file.filename} style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '.4rem', padding: '.45rem .5rem', background: 'rgba(255,255,255,0.035)', borderRadius: 5 }}>
                      <span title={file.display_name} style={{ fontSize: '.75rem', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{file.display_name}</span>
                      <button onClick={() => handleDeletePdf(file)} disabled={deleteStatus?.state === 'deleting'}
                        style={{ flexShrink: 0, background: 'transparent', border: 'none', color: '#f87171', fontSize: '.68rem', cursor: deleteStatus?.state === 'deleting' ? 'wait' : 'pointer' }}>
                        {deleteStatus?.filename === file.filename && deleteStatus.state === 'deleting' ? 'Deleting…' : 'Delete'}
                      </button>
                      {deleteStatus?.filename === file.filename && deleteStatus.message && <span role="status" style={{ flexBasis: '100%', fontSize: '.68rem', color: deleteStatus.state === 'error' ? '#f87171' : '#4ade80' }}>{deleteStatus.message}</span>}
                    </div>)}
                  </div>
                </details>
              )) : (
                <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>No study documents uploaded yet.</p>
              )}
            </div>
          </div>

        </div>

        <section className="glass-panel card" style={{ marginTop: '1.25rem' }}>
          <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: '1rem', flexWrap: 'wrap', marginBottom: '.85rem' }}>
            <div>
              <span className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>YOUR LIBRARY</span>
              <h2 style={{ fontFamily: 'Newsreader, serif', fontSize: '1.5rem', color: 'var(--primary)', marginTop: '.25rem' }}>Saved summaries</h2>
            </div>
            <span style={{ fontSize: '.75rem', color: 'var(--text-muted)' }}>{savedSummaries.length} saved</span>
          </div>
          {savedSummaries.length ? <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(260px, 100%), 1fr))', gap: '.75rem' }}>
            {savedSummaries.map(item => <details key={item.id} className="saved-summary">
              <summary><span>{item.title}</span><button type="button" onClick={event => { event.preventDefault(); event.stopPropagation(); handleDeleteSummary(item.id); }}>Delete</button></summary>
              <small>{item.subject}{item.topic ? ` · ${item.topic}` : ''} · {item.created_at}</small>
              <p>{item.summary}</p>
            </details>)}
          </div> : <p style={{ fontSize: '.85rem', color: 'var(--text-muted)', margin: 0 }}>Summaries you save from Study tools will appear here.</p>}
        </section>

        {subjectPrompt && <div role="presentation" onMouseDown={event => { if (event.target === event.currentTarget) answerSubjectPrompt(null); }}
          style={{ position: 'fixed', inset: 0, zIndex: 1000, display: 'grid', placeItems: 'center', padding: '1rem', background: 'rgba(0,0,0,.68)', backdropFilter: 'blur(6px)' }}>
          <section role="dialog" aria-modal="true" aria-labelledby="subject-confirm-title" className="glass-panel"
            style={{ width: 'min(100%, 460px)', borderRadius: 'var(--radius-xl)', padding: '1.5rem', boxShadow: '0 24px 80px rgba(0,0,0,.45)' }}>
            <span className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>PDF SUBJECT</span>
            <h2 id="subject-confirm-title" style={{ fontFamily: 'Newsreader, serif', fontSize: '1.65rem', margin: '.35rem 0 .5rem' }}>Confirm this folder name</h2>
            <p style={{ color: 'var(--on-surface-variant)', fontSize: '.88rem', marginBottom: '1rem' }}>Gemini classified “{subjectPrompt.fileName}” as <strong>{subjectPrompt.suggested}</strong>. Keep it or edit the subject before CogniSync creates the folder.</p>
            <label className="label-sm" htmlFor="confirmed-subject">Subject name</label>
            <input id="confirmed-subject" autoFocus maxLength={100} className="ghost-input" value={subjectEdit}
              onChange={event => setSubjectEdit(event.target.value)} onKeyDown={event => { if (event.key === 'Enter' && subjectEdit.trim()) answerSubjectPrompt(subjectEdit.trim()); }} />
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '.65rem', marginTop: '1.25rem' }}>
              <button type="button" className="secondary-button" onClick={() => answerSubjectPrompt(null)}>Cancel upload</button>
              <button type="button" className="glow-button" disabled={!subjectEdit.trim()} onClick={() => answerSubjectPrompt(subjectEdit.trim())}>Confirm subject</button>
            </div>
          </section>
        </div>}
      </main>
    </div>
  );
}

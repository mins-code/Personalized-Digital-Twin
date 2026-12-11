import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  dismissDelayedQuiz,
  generateDelayedQuiz,
  getDelayedQuizzes,
  listSyllabuses,
  scheduleDelayedQuiz,
} from '../api';

const INTERVAL_OPTIONS = [1, 3, 7, 14];

function formatDateTime(value) {
  if (!value) return 'Scheduled';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

function isScheduleDue(item) {
  if (item.is_due || item.status === 'due') return true;
  if (item.status !== 'pending' || !item.scheduled_for) return false;
  const dt = new Date(item.scheduled_for);
  return !Number.isNaN(dt.getTime()) && dt.getTime() <= Date.now();
}

export default function DelayedQuizPanel({ compact = false, subjects: propSubjects = [], defaultSubject = '' }) {
  const navigate = useNavigate();
  const [schedules, setSchedules] = useState([]);
  const [availableSubjects, setAvailableSubjects] = useState(propSubjects);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [showForm, setShowForm] = useState(false);
  const [showAll, setShowAll] = useState(!compact);

  const [subject, setSubject] = useState(defaultSubject || propSubjects[0] || '');
  const [topic, setTopic] = useState('');
  const [intervalDays, setIntervalDays] = useState(3);
  const [scheduling, setScheduling] = useState(false);

  const loadSchedules = useCallback(async () => {
    try {
      const res = await getDelayedQuizzes();
      const list = res.data?.schedules || res.data?.delayed_quizzes || res.data?.items || [];
      setSchedules(Array.isArray(list) ? list : []);
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not load delayed retention quizzes.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSchedules();
  }, [loadSchedules]);

  useEffect(() => {
    if (propSubjects.length > 0) {
      setAvailableSubjects(propSubjects);
      setSubject((cur) => cur || defaultSubject || propSubjects[0] || '');
      return;
    }
    listSyllabuses()
      .then((res) => {
        const files = res.data?.syllabuses || [];
        const unique = [...new Set(files.map((f) => f.subject).filter(Boolean))];
        setAvailableSubjects(unique);
        setSubject((cur) => cur || defaultSubject || unique[0] || '');
      })
      .catch(() => {});
  }, [propSubjects, defaultSubject]);

  const handleSchedule = async (e) => {
    e.preventDefault();
    if (!subject.trim() || !topic.trim()) {
      setError('Enter both a subject and a topic to schedule a delayed check.');
      return;
    }
    setScheduling(true);
    setError('');
    setNotice('');
    try {
      await scheduleDelayedQuiz({
        subject: subject.trim(),
        topic: topic.trim(),
        interval_days: Number(intervalDays),
      });
      setTopic('');
      setShowForm(false);
      setNotice(`Scheduled a ${intervalDays}-day delayed retention check for ${subject.trim()}.`);
      await loadSchedules();
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not schedule delayed quiz.');
    } finally {
      setScheduling(false);
    }
  };

  const handleTakeQuiz = async (item) => {
    setBusyId(item.id);
    setError('');
    setNotice('');
    try {
      const res = await generateDelayedQuiz(item.id);
      const questions = res.data?.questions || [];
      if (!questions.length) {
        setError('No questions were generated for this delayed check. Ensure your subject PDF is indexed.');
        return;
      }
      navigate('/quiz', {
        state: {
          questions,
          topic: res.data?.topic || item.topic || 'Delayed retention check',
          subject: res.data?.subject || item.subject || '',
          difficulty: res.data?.difficulty || 'medium',
          delayedScheduleId: item.id,
          delayIntervalDays: item.interval_days,
          initialScore: item.initial_score ?? null,
          isDelayedRetention: true,
        },
      });
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not generate delayed retention quiz.');
    } finally {
      setBusyId(null);
    }
  };

  const handleDismiss = async (item) => {
    setBusyId(item.id);
    setError('');
    setNotice('');
    try {
      await dismissDelayedQuiz(item.id, { status: 'missed' });
      setNotice(`Marked "${item.topic || item.subject}" delayed check as dismissed.`);
      await loadSchedules();
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not dismiss delayed check.');
    } finally {
      setBusyId(null);
    }
  };

  const activeItems = schedules.filter((s) => s.status === 'pending' || s.status === 'due');
  const dueItems = activeItems.filter(isScheduleDue);
  const completedCount = schedules.filter((s) => s.status === 'completed').length;
  const visibleItems = compact && !showAll ? activeItems.slice(0, 4) : activeItems;

  return (
    <section className="glass-panel card" style={{ display: 'grid', gap: '1rem' }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '0.75rem' }}>
        <div>
          <p className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>
            DELAYED RETENTION CHECKS
          </p>
          <h2 style={{ fontSize: compact ? '1.35rem' : '1.6rem', marginTop: '0.2rem' }}>
            Spaced recall queue
          </h2>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
          {dueItems.length > 0 && (
            <span className="cs-badge cs-badge-supported">
              {dueItems.length} due now
            </span>
          )}
          <span className="cs-badge cs-badge-muted">
            {completedCount} completed
          </span>
          <button
            type="button"
            className="secondary-button"
            onClick={() => setShowForm((v) => !v)}
          >
            {showForm ? 'Close' : '+ Schedule check'}
          </button>
        </div>
      </div>

      {showForm && (
        <form
          onSubmit={handleSchedule}
          style={{
            display: 'grid',
            gap: '0.75rem',
            padding: '1rem',
            borderRadius: '0.9rem',
            background: 'rgba(13, 17, 13, 0.5)',
            border: '1px solid rgba(201, 214, 155, 0.14)',
          }}
        >
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '0.75rem' }}>
            <div>
              <label className="label-sm" style={{ marginBottom: '0.35rem' }}>Subject</label>
              {availableSubjects.length > 0 ? (
                <select
                  className="ghost-select"
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                >
                  {availableSubjects.map((s) => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </select>
              ) : (
                <input
                  className="ghost-input"
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  placeholder="e.g. Operating Systems"
                />
              )}
            </div>
            <div>
              <label className="label-sm" style={{ marginBottom: '0.35rem' }}>Topic</label>
              <input
                className="ghost-input"
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                placeholder="e.g. Page replacement"
              />
            </div>
            <div>
              <label className="label-sm" style={{ marginBottom: '0.35rem' }}>Delay interval</label>
              <select
                className="ghost-select"
                value={intervalDays}
                onChange={(e) => setIntervalDays(Number(e.target.value))}
              >
                {INTERVAL_OPTIONS.map((days) => (
                  <option key={days} value={days}>
                    In {days} {days === 1 ? 'day' : 'days'}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
            <button type="submit" className="glow-button" disabled={scheduling}>
              {scheduling ? 'Scheduling…' : 'Save delayed check'}
            </button>
          </div>
        </form>
      )}

      {error && <p className="msg-error" style={{ marginTop: 0 }}>{error}</p>}
      {notice && <p className="msg-success" style={{ marginTop: 0 }}>{notice}</p>}

      {loading ? (
        <p className="text-sm text-on-surface-variant">Loading delayed retention schedule…</p>
      ) : activeItems.length === 0 ? (
        <p className="text-sm text-on-surface-variant">
          No pending delayed retention quizzes. Schedule one after finishing a study topic so CogniSync can measure real multi-day recall.
        </p>
      ) : (
        <div style={{ display: 'grid', gap: '0.65rem' }}>
          {visibleItems.map((item) => {
            const due = isScheduleDue(item);
            const isBusy = busyId === item.id;
            return (
              <div key={item.id} className={`delayed-item${due ? ' due' : ''}`}>
                <div style={{ minWidth: 0, flex: '1 1 220px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
                    <strong style={{ color: 'var(--primary)', fontSize: '0.95rem' }}>
                      {item.topic || item.subject}
                    </strong>
                    <span className="cs-badge cs-badge-muted">{item.subject}</span>
                    {due ? (
                      <span className="cs-badge cs-badge-supported">Due</span>
                    ) : (
                      <span className="cs-badge cs-badge-insufficient">
                        {item.interval_days ? `${item.interval_days}d delay` : 'Upcoming'}
                      </span>
                    )}
                    {item.is_overdue && (
                      <span className="cs-badge cs-badge-contradicted">Overdue</span>
                    )}
                  </div>
                  <p className="text-xs text-on-surface-variant" style={{ marginTop: '0.25rem' }}>
                    Scheduled for {formatDateTime(item.scheduled_for)}
                    {item.initial_score != null ? ` · Initial score: ${Math.round(item.initial_score)}%` : ''}
                  </p>
                </div>

                <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className={due ? 'glow-button' : 'secondary-button'}
                    onClick={() => handleTakeQuiz(item)}
                    disabled={isBusy}
                  >
                    {isBusy ? 'Generating…' : 'Take delayed quiz'}
                  </button>
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => handleDismiss(item)}
                    disabled={isBusy}
                  >
                    Dismiss
                  </button>
                </div>
              </div>
            );
          })}

          {compact && activeItems.length > 4 && (
            <button
              type="button"
              className="secondary-button"
              onClick={() => setShowAll((v) => !v)}
              style={{ justifySelf: 'start' }}
            >
              {showAll ? 'Show fewer' : `Show all ${activeItems.length} scheduled checks`}
            </button>
          )}
        </div>
      )}
    </section>
  );
}

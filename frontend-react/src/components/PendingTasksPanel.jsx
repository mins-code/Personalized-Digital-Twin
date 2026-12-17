import { useCallback, useEffect, useId, useState } from 'react';
import {
  addPendingTask,
  deletePendingTask,
  getPendingTasks,
  listSyllabuses,
  updatePendingTask,
} from '../api';

function formatDueDate(value) {
  if (!value) return null;
  const parsed = new Date(`${value}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}

export default function PendingTasksPanel({ compact = false, onChanged = null }) {
  const uid = useId();
  const titleId = `${uid}-task-title`;
  const subjectId = `${uid}-task-subject`;
  const subjectListId = `${uid}-task-subjects`;
  const dueDateId = `${uid}-task-due`;
  const effortId = `${uid}-task-effort`;

  const [tasks, setTasks] = useState([]);
  const [summary, setSummary] = useState(null);
  const [subjects, setSubjects] = useState([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [busyId, setBusyId] = useState(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const [showForm, setShowForm] = useState(!compact);
  const [showCompleted, setShowCompleted] = useState(false);

  const [title, setTitle] = useState('');
  const [subject, setSubject] = useState('');
  const [dueDate, setDueDate] = useState('');
  const [effortHours, setEffortHours] = useState('');

  const loadTasks = useCallback(async () => {
    try {
      const res = await getPendingTasks({ status: 'all' });
      const list = Array.isArray(res.data?.tasks) ? res.data.tasks : [];
      setTasks(list);
      setSummary(res.data?.summary || null);
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not load pending tasks.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadTasks();
    listSyllabuses()
      .then((res) => {
        const files = res.data?.syllabuses || [];
        setSubjects([...new Set(files.map((f) => f.subject).filter(Boolean))]);
      })
      .catch(() => {});
  }, [loadTasks]);

  const notifyChanged = () => {
    if (typeof onChanged === 'function') {
      onChanged();
    }
  };

  const handleAdd = async (e) => {
    e.preventDefault();
    if (!title.trim()) {
      setError('Enter a task title.');
      return;
    }
    const parsedEffort = effortHours.trim() === '' ? null : Number(effortHours);
    if (parsedEffort != null && (Number.isNaN(parsedEffort) || parsedEffort < 0.25 || parsedEffort > 200)) {
      setError('Estimated effort must be between 0.25 and 200 hours.');
      return;
    }

    setSubmitting(true);
    setError('');
    setNotice('');
    try {
      await addPendingTask({
        title: title.trim(),
        subject: subject.trim() || null,
        due_date: dueDate || null,
        estimated_effort_hours: parsedEffort,
      });
      setTitle('');
      setSubject('');
      setDueDate('');
      setEffortHours('');
      if (compact) setShowForm(false);
      setNotice('Task added to your workload backlog.');
      await loadTasks();
      notifyChanged();
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not add pending task.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleStatus = async (task) => {
    const nextStatus = task.status === 'completed' ? 'pending' : 'completed';
    setBusyId(task.id);
    setError('');
    setNotice('');
    try {
      await updatePendingTask(task.id, { status: nextStatus });
      setNotice(nextStatus === 'completed' ? `Completed "${task.title}".` : `Reopened "${task.title}".`);
      await loadTasks();
      notifyChanged();
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not update task status.');
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async (task) => {
    setBusyId(task.id);
    setError('');
    setNotice('');
    try {
      await deletePendingTask(task.id);
      setNotice(`Deleted "${task.title}".`);
      await loadTasks();
      notifyChanged();
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not delete task.');
    } finally {
      setBusyId(null);
    }
  };

  const openTasks = tasks.filter((t) => t.status !== 'completed');
  const completedTasks = tasks.filter((t) => t.status === 'completed');

  const pendingCount =
    summary?.pending_count != null ? summary.pending_count : openTasks.length;

  const computedEffort = openTasks.reduce((acc, item) => {
    const val = Number(item.estimated_effort_hours);
    return Number.isFinite(val) && val > 0 ? acc + val : acc;
  }, 0);
  const totalEffortHours =
    summary?.estimated_pending_effort_hours != null
      ? Number(summary.estimated_pending_effort_hours)
      : openTasks.some((t) => t.estimated_effort_hours != null)
        ? Math.round(computedEffort * 10) / 10
        : null;

  return (
    <section
      className="glass-panel card"
      aria-label="Pending tasks and effort backlog"
      style={{ display: 'grid', gap: '1rem', minWidth: 0 }}
    >
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '0.75rem',
        }}
      >
        <div style={{ minWidth: 0 }}>
          <p className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>
            PENDING TASKS &amp; EFFORT
          </p>
          <h2 style={{ fontSize: compact ? '1.35rem' : '1.55rem', marginTop: '0.2rem' }}>
            Academic task backlog
          </h2>
          <p className="text-xs text-on-surface-variant" style={{ marginTop: '0.25rem' }}>
            Student-supplied tasks feed into Academic Workload.
          </p>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
          <span className="cs-badge cs-badge-supported">
            {pendingCount} open {pendingCount === 1 ? 'task' : 'tasks'}
          </span>
          <span className="cs-badge cs-badge-muted">
            {totalEffortHours != null && totalEffortHours > 0
              ? `${totalEffortHours.toFixed(1)}h est. effort`
              : 'Effort optional'}
          </span>
          <button
            type="button"
            className="secondary-button"
            onClick={() => setShowForm((v) => !v)}
          >
            {showForm ? 'Hide form' : '+ Add task'}
          </button>
        </div>
      </div>

      {showForm && (
        <form
          onSubmit={handleAdd}
          style={{
            display: 'grid',
            gap: '0.85rem',
            padding: '1rem',
            borderRadius: '0.9rem',
            background: 'rgba(13, 17, 13, 0.5)',
            border: '1px solid rgba(201, 214, 155, 0.14)',
          }}
        >
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(min(180px, 100%), 1fr))',
              gap: '0.75rem',
            }}
          >
            <div style={{ minWidth: 0 }}>
              <label className="label-sm" htmlFor={titleId} style={{ marginBottom: '0.35rem' }}>
                Task title *
              </label>
              <input
                id={titleId}
                className="ghost-input"
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g. Lab 4 report"
                required
              />
            </div>

            <div style={{ minWidth: 0 }}>
              <label className="label-sm" htmlFor={subjectId} style={{ marginBottom: '0.35rem' }}>
                Subject (optional)
              </label>
              <input
                id={subjectId}
                list={subjects.length > 0 ? subjectListId : undefined}
                className="ghost-input"
                type="text"
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                placeholder="e.g. Algorithms"
              />
              {subjects.length > 0 && (
                <datalist id={subjectListId}>
                  {subjects.map((s) => (
                    <option key={s} value={s} />
                  ))}
                </datalist>
              )}
            </div>

            <div style={{ minWidth: 0 }}>
              <label className="label-sm" htmlFor={dueDateId} style={{ marginBottom: '0.35rem' }}>
                Due date (optional)
              </label>
              <input
                id={dueDateId}
                className="ghost-input"
                type="date"
                value={dueDate}
                onChange={(e) => setDueDate(e.target.value)}
              />
            </div>

            <div style={{ minWidth: 0 }}>
              <label className="label-sm" htmlFor={effortId} style={{ marginBottom: '0.35rem' }}>
                Est. effort (hours)
              </label>
              <input
                id={effortId}
                className="ghost-input"
                type="number"
                min="0.25"
                max="200"
                step="0.25"
                value={effortHours}
                onChange={(e) => setEffortHours(e.target.value)}
                placeholder="e.g. 2.5"
              />
            </div>
          </div>

          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <button type="submit" className="glow-button" disabled={submitting}>
              {submitting ? 'Adding…' : 'Add pending task'}
            </button>
          </div>
        </form>
      )}

      {error && (
        <p className="msg-error" role="alert" style={{ marginTop: 0 }}>
          {error}
        </p>
      )}
      {notice && (
        <p className="msg-success" role="status" style={{ marginTop: 0 }}>
          {notice}
        </p>
      )}

      {loading ? (
        <p className="text-sm text-on-surface-variant">Loading pending tasks…</p>
      ) : openTasks.length === 0 ? (
        <p className="text-sm text-on-surface-variant">
          No open tasks right now. Add assignments, lab reports, or revision goals with optional effort hours to include them in your Academic Workload score.
        </p>
      ) : (
        <div style={{ display: 'grid', gap: '0.6rem' }}>
          {openTasks.map((task) => {
            const isBusy = busyId === task.id;
            const dueLabel = formatDueDate(task.due_date);
            return (
              <div
                key={task.id}
                className="delayed-item"
                style={{ alignItems: 'center', minWidth: 0 }}
              >
                <div style={{ minWidth: 0, flex: '1 1 200px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', flexWrap: 'wrap' }}>
                    <strong style={{ color: 'var(--primary)', fontSize: '0.94rem', wordBreak: 'break-word' }}>
                      {task.title}
                    </strong>
                    {task.subject && (
                      <span className="cs-badge cs-badge-muted">{task.subject}</span>
                    )}
                    {task.estimated_effort_hours != null && (
                      <span className="cs-badge cs-badge-insufficient">
                        {Number(task.estimated_effort_hours).toFixed(1)}h
                      </span>
                    )}
                  </div>
                  {dueLabel && (
                    <p className="text-xs text-on-surface-variant" style={{ marginTop: '0.2rem' }}>
                      Due {dueLabel}
                    </p>
                  )}
                </div>

                <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => handleToggleStatus(task)}
                    disabled={isBusy}
                  >
                    {isBusy ? 'Saving…' : 'Complete'}
                  </button>
                  <button
                    type="button"
                    className="danger-button"
                    onClick={() => handleDelete(task)}
                    disabled={isBusy}
                  >
                    Delete
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {completedTasks.length > 0 && (
        <div style={{ display: 'grid', gap: '0.6rem' }}>
          <button
            type="button"
            className="secondary-button"
            style={{ justifySelf: 'start' }}
            onClick={() => setShowCompleted((v) => !v)}
            aria-expanded={showCompleted}
          >
            {showCompleted
              ? `Hide completed (${completedTasks.length})`
              : `Show completed (${completedTasks.length})`}
          </button>

          {showCompleted && (
            <div style={{ display: 'grid', gap: '0.5rem' }}>
              {completedTasks.map((task) => {
                const isBusy = busyId === task.id;
                return (
                  <div
                    key={task.id}
                    className="delayed-item"
                    style={{ opacity: 0.72, minWidth: 0 }}
                  >
                    <div style={{ minWidth: 0, flex: '1 1 200px' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', flexWrap: 'wrap' }}>
                        <span style={{ textDecoration: 'line-through', color: 'var(--on-surface-variant)', wordBreak: 'break-word' }}>
                          {task.title}
                        </span>
                        {task.subject && (
                          <span className="cs-badge cs-badge-muted">{task.subject}</span>
                        )}
                      </div>
                    </div>
                    <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap' }}>
                      <button
                        type="button"
                        className="secondary-button"
                        onClick={() => handleToggleStatus(task)}
                        disabled={isBusy}
                      >
                        Reopen
                      </button>
                      <button
                        type="button"
                        className="danger-button"
                        onClick={() => handleDelete(task)}
                        disabled={isBusy}
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </section>
  );
}

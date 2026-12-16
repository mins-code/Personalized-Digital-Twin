import React, { useState, useEffect, useMemo } from 'react';
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  BarElement,
  Title,
  Tooltip,
  Legend,
  Filler,
} from 'chart.js';
import { Line, Bar } from 'react-chartjs-2';
import { getQuizHistory } from '../api';
import { useAuth } from '../contexts/AuthContext';
import NoiseOverlay from '../components/NoiseOverlay';
import { Link } from 'react-router-dom';

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, BarElement, Title, Tooltip, Legend, Filler);

function StatCard({ icon, label, value, sub, accent }) {
  return (
    <div className="glass-panel" style={{ padding: '1.5rem', display: 'flex', flexDirection: 'column', gap: '0.4rem' }}>
      <span style={{ fontSize: '1.4rem' }}>{icon}</span>
      <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)', fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.05em' }}>{label}</span>
      <span style={{ fontSize: '1.9rem', fontWeight: 700, color: accent || 'var(--text-primary)', lineHeight: 1 }}>{value}</span>
      {sub && <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>{sub}</span>}
    </div>
  );
}

export default function AnalyticsPage() {
  const { user } = useAuth();
  const [attempts, setAttempts] = useState([]);
  const [subjects, setSubjects] = useState([]);
  const [selectedSubject, setSelectedSubject] = useState('');
  const [quizTypeFilter, setQuizTypeFilter] = useState('all'); // 'all' | 'immediate' | 'delayed'
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    getQuizHistory({ limit: 'all' })
      .then(res => {
        const list = res.data?.attempts || res.data?.history || [];
        setAttempts(list);
        const subj = res.data?.subjects || [...new Set(list.map(a => a.subject).filter(Boolean))].sort();
        setSubjects(subj);
      })
      .catch(e => setError(e?.response?.data?.error || 'Failed to load analytics data.'))
      .finally(() => setLoading(false));
  }, []);

  const subjectScoped = useMemo(() => {
    if (!selectedSubject) return attempts;
    return attempts.filter(a => a.subject === selectedSubject);
  }, [attempts, selectedSubject]);

  const immediateAttempts = useMemo(
    () => subjectScoped.filter(a => !a.is_delayed_retention),
    [subjectScoped],
  );
  const delayedAttempts = useMemo(
    () => subjectScoped.filter(a => Boolean(a.is_delayed_retention)),
    [subjectScoped],
  );

  const filteredAttempts = useMemo(() => {
    if (quizTypeFilter === 'immediate') return immediateAttempts;
    if (quizTypeFilter === 'delayed') return delayedAttempts;
    return subjectScoped;
  }, [subjectScoped, immediateAttempts, delayedAttempts, quizTypeFilter]);

  // API returns newest-first (ORDER BY id DESC); reverse for chronological timeline
  const chronological = useMemo(() => [...filteredAttempts].reverse(), [filteredAttempts]);

  const scores = chronological.map(a => Number(a.score));
  const labels = chronological.map((a, idx) => {
    const datePart = a.created_at ? String(a.created_at).slice(5, 10) : `#${idx + 1}`;
    const tag = a.is_delayed_retention ? ' (D)' : '';
    return `${datePart}${tag}`;
  });

  const totalLogs = scores.length;
  const avgScore = totalLogs > 0 ? (scores.reduce((a, b) => a + b, 0) / totalLogs).toFixed(1) : null;
  const immediateAvg = immediateAttempts.length > 0
    ? (immediateAttempts.reduce((sum, a) => sum + Number(a.score), 0) / immediateAttempts.length).toFixed(1)
    : null;
  const delayedAvg = delayedAttempts.length > 0
    ? (delayedAttempts.reduce((sum, a) => sum + Number(a.score), 0) / delayedAttempts.length).toFixed(1)
    : null;

  const trend = totalLogs >= 2
    ? scores[scores.length - 1] - scores[0] > 0 ? 'up' : scores[scores.length - 1] - scores[0] < 0 ? 'down' : 'flat'
    : 'flat';
  const best = totalLogs > 0 ? Math.max(...scores).toFixed(1) : null;
  const latest = totalLogs > 0 ? scores[scores.length - 1].toFixed(1) : null;

  const lineData = {
    labels,
    datasets: [{
      label: 'Quiz score',
      data: scores,
      borderColor: '#b4915a',
      backgroundColor: 'rgba(180,145,90,0.12)',
      fill: true,
      tension: 0.35,
      pointRadius: 5,
      pointBackgroundColor: chronological.map(a => a.is_delayed_retention ? '#dbe9b2' : '#f4dfcb'),
      pointBorderColor: '#11140e',
      pointBorderWidth: 1.5,
    }],
  };

  const lineOptions = {
    responsive: true,
    plugins: {
      legend: { display: false },
      tooltip: {
        callbacks: {
          label: ctx => {
            const item = chronological[ctx.dataIndex];
            const kind = item?.is_delayed_retention
              ? `Delayed Retention${item.delay_interval_days ? ` (${item.delay_interval_days}d)` : ''}`
              : 'Immediate Quiz';
            const subj = item?.subject ? `${item.subject} · ` : '';
            return `${subj}${kind}: ${ctx.parsed.y.toFixed(1)}%`;
          },
        },
      },
    },
    scales: {
      x: {
        ticks: { color: 'rgba(255,255,255,0.45)', maxTicksLimit: 12 },
        grid: { color: 'rgba(255,255,255,0.05)' },
      },
      y: {
        min: 0, max: 100,
        ticks: { color: 'rgba(255,255,255,0.45)', callback: v => `${v}%` },
        grid: { color: 'rgba(255,255,255,0.05)' },
      },
    },
  };

  // Distribution bar chart — bin scores into ranges (counting ALL 100% scores accurately)
  const bins = [0, 20, 40, 60, 80, 100];
  const binLabels = ['0–20', '20–40', '40–60', '60–80', '80–100'];
  const binCounts = binLabels.map((_, i) =>
    scores.filter(s => (i === binLabels.length - 1 ? s >= bins[i] && s <= bins[i + 1] : s >= bins[i] && s < bins[i + 1])).length
  );

  const barData = {
    labels: binLabels,
    datasets: [{
      label: 'Attempts',
      data: binCounts,
      backgroundColor: [
        'rgba(248,113,113,0.6)',
        'rgba(251,191,36,0.6)',
        'rgba(180,145,90,0.6)',
        'rgba(96,165,250,0.6)',
        'rgba(74,222,128,0.6)',
      ],
      borderRadius: 6,
    }],
  };

  const barOptions = {
    responsive: true,
    plugins: { legend: { display: false } },
    scales: {
      x: { ticks: { color: 'rgba(255,255,255,0.45)' }, grid: { color: 'rgba(255,255,255,0.05)' } },
      y: {
        beginAtZero: true,
        ticks: { color: 'rgba(255,255,255,0.45)', stepSize: 1 },
        grid: { color: 'rgba(255,255,255,0.05)' },
      },
    },
  };

  return (
    <div className="page-container ambient-bg">
      <NoiseOverlay />
      <main className="page-main" style={{ maxWidth: 1100 }}>
        <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between', marginBottom: '1.5rem', flexWrap: 'wrap', gap: '1rem' }}>
          <div>
            <h1 className="newsreader" style={{ fontSize: '2.1rem', marginBottom: '0.3rem', color: 'var(--text-primary)' }}>
              Quiz Progress
            </h1>
            <p style={{ color: 'var(--text-muted)', fontSize: '0.93rem', margin: 0 }}>
              {user?.student_id ? `${user.student_id} · ` : ''}Complete history across all recorded immediate &amp; delayed retention quizzes
            </p>
          </div>
          <Link to="/log" className="glow-button" style={{ textDecoration: 'none', fontSize: '0.88rem', padding: '0.55rem 1.25rem' }}>
            + Log Study Session
          </Link>
        </div>

        {/* Filters bar */}
        {!loading && !error && attempts.length > 0 && (
          <div className="glass-panel" style={{
            padding: '1rem 1.25rem', marginBottom: '1.5rem',
            display: 'flex', flexWrap: 'wrap', gap: '1rem', alignItems: 'center', justifyContent: 'space-between',
          }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap' }}>
              <label className="label-sm" htmlFor="analytics-subject-filter" style={{ margin: 0 }}>Subject</label>
              <select
                id="analytics-subject-filter"
                className="ghost-select"
                style={{ width: 'auto', minWidth: 190, minHeight: 38, padding: '0.45rem 2.2rem 0.45rem 0.75rem', fontSize: '0.85rem' }}
                value={selectedSubject}
                onChange={e => setSelectedSubject(e.target.value)}
              >
                <option value="">All subjects ({attempts.length})</option>
                {subjects.map(subj => (
                  <option key={subj} value={subj}>{subj}</option>
                ))}
              </select>
            </div>

            <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap', alignItems: 'center' }}>
              {[
                ['all', `All (${subjectScoped.length})`],
                ['immediate', `Immediate (${immediateAttempts.length})`],
                ['delayed', `Delayed Retention (${delayedAttempts.length})`],
              ].map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  className={quizTypeFilter === key ? 'glow-button' : 'secondary-button'}
                  style={{ minHeight: 34, padding: '0.35rem 0.75rem', fontSize: '0.78rem' }}
                  onClick={() => setQuizTypeFilter(key)}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Loading */}
        {loading && (
          <div className="glass-panel" style={{ padding: '3rem', textAlign: 'center', color: 'var(--text-muted)' }}>
            <div style={{ fontSize: '1.5rem', marginBottom: '0.75rem' }}>⏳</div>
            Loading analytics…
          </div>
        )}

        {/* Error */}
        {error && !loading && (
          <div className="glass-panel" style={{ padding: '2rem', textAlign: 'center' }}>
            <p style={{ color: '#f87171', marginBottom: '1rem' }}>{error}</p>
            <Link to="/quiz-setup" className="glow-button" style={{ textDecoration: 'none', fontSize: '0.88rem' }}>
              Create a Quiz
            </Link>
          </div>
        )}

        {/* Empty state */}
        {!loading && !error && attempts.length === 0 && (
          <div className="glass-panel" style={{ padding: '3rem 2rem', textAlign: 'center' }}>
            <div style={{ fontSize: '2.5rem', marginBottom: '1rem' }}>📊</div>
            <h2 className="newsreader" style={{ fontSize: '1.5rem', marginBottom: '0.5rem' }}>No data yet</h2>
            <p style={{ color: 'var(--text-muted)', marginBottom: '1.5rem', fontSize: '0.92rem' }}>
              Take a quiz generated from your uploaded study material to record your first score.
            </p>
            <Link to="/quiz-setup" className="glow-button" style={{ textDecoration: 'none' }}>
              Create a Quiz
            </Link>
          </div>
        )}

        {/* Filtered empty state */}
        {!loading && !error && attempts.length > 0 && totalLogs === 0 && (
          <div className="glass-panel" style={{ padding: '2.5rem 2rem', textAlign: 'center' }}>
            <h2 className="newsreader" style={{ fontSize: '1.35rem', marginBottom: '0.5rem' }}>No matching quizzes</h2>
            <p style={{ color: 'var(--text-muted)', fontSize: '0.88rem', marginBottom: '1rem' }}>
              No {quizTypeFilter === 'delayed' ? 'delayed retention' : quizTypeFilter} quizzes recorded for {selectedSubject || 'this filter'} yet.
            </p>
            <button type="button" className="secondary-button" onClick={() => { setSelectedSubject(''); setQuizTypeFilter('all'); }}>
              Reset filters
            </button>
          </div>
        )}

        {/* Main analytics */}
        {!loading && !error && totalLogs > 0 && (
          <>
            {/* Summary stat cards */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: '1rem', marginBottom: '1.25rem' }}>
              <StatCard icon="📋" label="Quiz Attempts" value={totalLogs} sub={selectedSubject ? selectedSubject : 'all recorded'} />
              <StatCard
                icon="🧠"
                label="Average Score"
                value={`${avgScore}%`}
                sub="across filtered attempts"
                accent={Number(avgScore) >= 75 ? '#4ade80' : Number(avgScore) >= 50 ? 'var(--tertiary-fixed)' : '#f87171'}
              />
              <StatCard
                icon="⚡"
                label="Immediate Avg"
                value={immediateAvg != null ? `${immediateAvg}%` : '—'}
                sub={`${immediateAttempts.length} immediate attempt${immediateAttempts.length === 1 ? '' : 's'}`}
                accent="var(--tertiary-fixed)"
              />
              <StatCard
                icon="🔁"
                label="Delayed Retention Avg"
                value={delayedAvg != null ? `${delayedAvg}%` : '—'}
                sub={`${delayedAttempts.length} delayed check${delayedAttempts.length === 1 ? '' : 's'}`}
                accent="var(--secondary-fixed)"
              />
              <StatCard
                icon="🏆"
                label="Highest / Latest"
                value={`${best}%`}
                sub={`Latest: ${latest}% (${trend === 'up' ? 'Improving' : trend === 'down' ? 'Declining' : 'Stable'})`}
                accent="#4ade80"
              />
            </div>

            {/* Quiz scores over time */}
            <div className="glass-panel" style={{ padding: '1.75rem 2rem', marginBottom: '1.5rem' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', flexWrap: 'wrap', gap: '0.5rem', marginBottom: '0.4rem' }}>
                <h3 style={{ fontSize: '1rem', fontWeight: 600, color: 'var(--text-primary)' }}>
                  Quiz Scores Over Time
                </h3>
                <div style={{ display: 'flex', gap: '0.85rem', fontSize: '0.73rem', color: 'var(--text-muted)' }}>
                  <span><span style={{ display: 'inline-block', width: 9, height: 9, borderRadius: '50%', background: '#f4dfcb', marginRight: 5 }} />Immediate</span>
                  <span><span style={{ display: 'inline-block', width: 9, height: 9, borderRadius: '50%', background: '#dbe9b2', marginRight: 5 }} />Delayed Retention</span>
                </div>
              </div>
              <p style={{ fontSize: '0.83rem', color: 'var(--text-muted)', marginBottom: '1.25rem', marginTop: 0 }}>
                All {totalLogs} matching quiz attempts ordered chronologically.
              </p>
              <Line data={lineData} options={lineOptions} />
            </div>

            {/* Distribution */}
            <div className="glass-panel" style={{ padding: '1.75rem 2rem', marginBottom: '1.5rem' }}>
              <h3 style={{ fontSize: '1rem', fontWeight: 600, marginBottom: '0.4rem', color: 'var(--text-primary)' }}>
                Score Distribution
              </h3>
              <p style={{ fontSize: '0.83rem', color: 'var(--text-muted)', marginBottom: '1.25rem', marginTop: 0 }}>
                Number of attempts in each score range (including all 100% scores in 80–100).
              </p>
              <Bar data={barData} options={barOptions} />
            </div>

            {/* Attempt History Table */}
            <div className="glass-panel" style={{ padding: '1.5rem 1.75rem', marginBottom: '1.5rem' }}>
              <h3 style={{ fontSize: '1rem', fontWeight: 600, marginBottom: '0.9rem', color: 'var(--text-primary)' }}>
                Recorded Quiz Attempts ({filteredAttempts.length})
              </h3>
              <div style={{ overflowX: 'auto' }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th>Subject</th>
                      <th>Topic</th>
                      <th>Type</th>
                      <th>Score</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredAttempts.slice(0, 30).map(item => (
                      <tr key={item.id}>
                        <td style={{ whiteSpace: 'nowrap', fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                          {item.created_at ? String(item.created_at).slice(0, 16) : '—'}
                        </td>
                        <td>{item.subject || 'General'}</td>
                        <td>{item.topic || '—'}</td>
                        <td>
                          {item.is_delayed_retention ? (
                            <span style={{
                              display: 'inline-block', padding: '0.2rem 0.55rem', borderRadius: 999,
                              background: 'rgba(191,205,143,0.16)', border: '1px solid rgba(219,233,169,0.32)',
                              color: 'var(--secondary-fixed)', fontSize: '0.72rem', fontWeight: 600,
                            }}>
                              Delayed Retention{item.delay_interval_days ? ` · ${item.delay_interval_days}d` : ''}
                            </span>
                          ) : (
                            <span style={{
                              display: 'inline-block', padding: '0.2rem 0.55rem', borderRadius: 999,
                              background: 'rgba(215,195,176,0.12)', border: '1px solid rgba(215,195,176,0.28)',
                              color: 'var(--tertiary-fixed)', fontSize: '0.72rem', fontWeight: 600,
                            }}>
                              Immediate
                            </span>
                          )}
                        </td>
                        <td style={{ fontWeight: 600, color: Number(item.score) >= 75 ? '#4ade80' : Number(item.score) >= 50 ? 'var(--tertiary-fixed)' : '#f87171' }}>
                          {Number(item.score).toFixed(1)}%
                          {item.is_delayed_retention && item.initial_score != null && (
                            <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)', fontWeight: 400, marginLeft: '0.4rem' }}>
                              (from {Math.round(item.initial_score)}%)
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Insight callout */}
            <div className="glass-panel" style={{ padding: '1.25rem 1.5rem', display: 'flex', alignItems: 'flex-start', gap: '1rem' }}>
              <span style={{ fontSize: '1.4rem', flexShrink: 0 }}>💡</span>
              <div>
                <p style={{ margin: 0, fontSize: '0.88rem', color: 'var(--text-secondary)', lineHeight: 1.6 }}>
                  <strong style={{ color: 'var(--secondary-fixed)' }}>Build your study history:</strong>{' '}
                  Log study sessions and take both immediate and delayed retention quizzes to compare short-term performance against long-term recall. Use the{' '}
                  <Link to="/simulator" style={{ color: 'var(--tertiary-fixed)', textDecoration: 'underline' }}>What-If Simulator</Link>{' '}
                  to inspect feature attributions, 80% prediction intervals, and delayed retention forecasts.
                </p>
              </div>
            </div>
          </>
        )}
      </main>
    </div>
  );
}


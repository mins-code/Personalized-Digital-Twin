import { Link, Navigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import NoiseOverlay from '../components/NoiseOverlay';

const features = [
  {
    icon: 'psychology',
    title: 'Study planning',
    desc: 'Explore schedule windows using your recorded classes, study logs, pending tasks, and available context. Estimates remain transparent about model vs fallback mode.',
  },
  {
    icon: 'auto_stories',
    title: 'Study Workspace',
    desc: 'Upload text or scanned course PDFs, retrieve relevant passages, verify simplified summaries against source text, and generate grounded topic quizzes.',
  },
  {
    icon: 'schedule',
    title: 'What-if planner',
    desc: 'Compare study-time, commute, and delayed-retention scenarios against your schedule and recorded context with intervals and clear non-causal notes.',
  },
];

export default function LandingPage() {
  const { isAuthenticated } = useAuth();
  if (isAuthenticated) return <Navigate to="/dashboard" replace />;

  return (
    <div
      className="page-container ambient-bg"
      style={{ minHeight: '100vh', display: 'flex', flexDirection: 'column', overflowX: 'hidden' }}
    >
      <NoiseOverlay />

      <main
        style={{
          flex: 1,
          width: '100%',
          position: 'relative',
          zIndex: 10,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
        }}
      >
        {/* ── Hero ── */}
        <section
          aria-labelledby="landing-hero-title"
          style={{
            width: '100%',
            maxWidth: '900px',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 'clamp(6rem, 12vw, 8.5rem) clamp(1rem, 4vw, 1.5rem) 3.5rem',
            textAlign: 'center',
          }}
        >
          <p className="label-sm text-on-surface-variant mb-6" style={{ letterSpacing: '0.25em' }}>
            Cognitive Digital Twin
          </p>

          <h1
            id="landing-hero-title"
            style={{
              fontFamily: 'DM Serif Display, Newsreader, serif',
              fontSize: 'clamp(2.6rem, 8vw, 5.2rem)',
              fontWeight: 400,
              lineHeight: 1.08,
              letterSpacing: '-0.025em',
              color: 'var(--primary)',
              marginBottom: '1.25rem',
              maxWidth: '100%',
              wordBreak: 'break-word',
            }}
          >
            CogniSync
          </h1>

          <p
            style={{
              fontSize: 'clamp(1rem, 2.4vw, 1.125rem)',
              lineHeight: 1.65,
              color: 'var(--on-surface-variant)',
              maxWidth: '58ch',
              marginBottom: '2.5rem',
            }}
          >
            Predict your quiz performance. Discover your best study windows.
            Build a study history, work with your course material, and explore study-time scenarios.
          </p>

          <div
            className="flex gap-4"
            style={{
              flexWrap: 'wrap',
              justifyContent: 'center',
              width: '100%',
              maxWidth: '420px',
            }}
          >
            <Link
              to="/register"
              className="glow-button"
              style={{ flex: '1 1 160px', minWidth: 0, padding: '0.85rem 1.5rem' }}
            >
              Create Profile
            </Link>
            <Link
              to="/login"
              className="secondary-button"
              style={{ flex: '1 1 160px', minWidth: 0, padding: '0.85rem 1.5rem' }}
            >
              Sign In
            </Link>
          </div>
        </section>

        {/* ── Feature cards ── */}
        <section
          aria-label="Core capabilities"
          style={{
            maxWidth: '1200px',
            margin: '0 auto',
            padding: '1rem clamp(1rem, 4vw, 1.5rem) 4.5rem',
            width: '100%',
          }}
        >
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(min(260px, 100%), 1fr))',
              gap: '1.25rem',
            }}
          >
            {features.map(({ icon, title, desc }) => (
              <article
                key={title}
                className="glass-panel"
                style={{ borderRadius: 'var(--radius-2xl)', padding: 'clamp(1.25rem, 3vw, 2rem)', minWidth: 0 }}
              >
                <span
                  className="material-symbols-outlined"
                  aria-hidden="true"
                  style={{ fontSize: '2rem', color: 'var(--tertiary)', marginBottom: '0.9rem', display: 'block' }}
                >
                  {icon}
                </span>
                <h2
                  style={{
                    fontFamily: 'DM Serif Display, Newsreader, serif',
                    fontSize: '1.3rem',
                    color: 'var(--primary)',
                    marginBottom: '0.65rem',
                  }}
                >
                  {title}
                </h2>
                <p style={{ color: 'var(--on-surface-variant)', fontSize: '0.92rem', lineHeight: 1.6 }}>
                  {desc}
                </p>
              </article>
            ))}
          </div>
        </section>
      </main>
    </div>
  );
}

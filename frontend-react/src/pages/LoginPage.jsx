import { useState } from 'react';
import { Navigate, Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import NoiseOverlay from '../components/NoiseOverlay';

export default function LoginPage() {
  const { isAuthenticated, login } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ student_id: '', password: '' });
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  if (isAuthenticated) return <Navigate to="/dashboard" replace />;

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      await login(form.student_id, form.password);
      navigate('/dashboard');
    } catch (err) {
      setError(err?.response?.data?.error || 'Invalid credentials. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      className="page-container ambient-bg"
      style={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 'clamp(5.5rem, 10vw, 6.5rem) clamp(1rem, 4vw, 2rem) 2.5rem',
        overflowX: 'hidden',
      }}
    >
      <NoiseOverlay />

      <main style={{ width: '100%', maxWidth: '440px', position: 'relative', zIndex: 10 }}>
        <section
          aria-labelledby="login-heading"
          className="glass-panel"
          style={{
            width: '100%',
            borderRadius: 'var(--radius-2xl)',
            padding: 'clamp(1.75rem, 5vw, 2.75rem) clamp(1.25rem, 5vw, 2.25rem)',
            position: 'relative',
            overflow: 'hidden',
          }}
        >
          {/* Ambient glow blob */}
          <div
            aria-hidden="true"
            style={{
              position: 'absolute',
              top: 0,
              right: 0,
              width: '16rem',
              height: '16rem',
              background: 'rgba(69,80,31,0.1)',
              borderRadius: '50%',
              filter: 'blur(80px)',
              transform: 'translate(25%, -25%)',
              pointerEvents: 'none',
            }}
          />

          <div style={{ position: 'relative', zIndex: 1 }}>
            <p className="label-sm text-on-surface-variant mb-4" style={{ textAlign: 'center' }}>
              Student Access
            </p>
            <h1
              id="login-heading"
              style={{
                fontFamily: 'DM Serif Display, Newsreader, serif',
                fontSize: 'clamp(2rem, 6vw, 2.5rem)',
                textAlign: 'center',
                color: 'var(--primary)',
                marginBottom: '2rem',
              }}
            >
              Sign In
            </h1>

            <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
              <div style={{ display: 'flex', flexDirection: 'column' }}>
                <label htmlFor="login-student-id" className="label-sm" style={{ marginBottom: '0.5rem' }}>
                  Student ID
                </label>
                <input
                  id="login-student-id"
                  className="ghost-input"
                  type="text"
                  value={form.student_id}
                  onChange={(e) => setForm({ ...form, student_id: e.target.value })}
                  placeholder="e.g. STU2024001"
                  required
                  autoComplete="username"
                />
              </div>

              <div style={{ display: 'flex', flexDirection: 'column' }}>
                <label htmlFor="login-password" className="label-sm" style={{ marginBottom: '0.5rem' }}>
                  Password
                </label>
                <input
                  id="login-password"
                  className="ghost-input"
                  type="password"
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                  placeholder="••••••••"
                  required
                  autoComplete="current-password"
                />
              </div>

              {error && (
                <p className="msg-error" role="alert" style={{ textAlign: 'center', marginTop: 0 }}>
                  {error}
                </p>
              )}

              <button className="glow-button w-full" type="submit" disabled={loading} style={{ marginTop: '0.25rem' }}>
                {loading ? 'Authenticating…' : 'Sign In to CogniSync'}
              </button>
            </form>

            <p style={{ textAlign: 'center', marginTop: '1.75rem', fontSize: '0.875rem', color: 'var(--on-surface-variant)' }}>
              No profile yet?{' '}
              <Link to="/register" style={{ color: 'var(--secondary-fixed)', textDecoration: 'underline' }}>
                Create your account
              </Link>
            </p>
          </div>
        </section>
      </main>
    </div>
  );
}

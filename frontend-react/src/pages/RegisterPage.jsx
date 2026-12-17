import { useState } from 'react';
import { Navigate, Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import NoiseOverlay from '../components/NoiseOverlay';

export default function RegisterPage() {
  const { isAuthenticated, register } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ student_id: '', password: '', confirm_password: '' });
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  if (isAuthenticated) return <Navigate to="/dashboard" replace />;

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    if (form.password !== form.confirm_password) {
      setError('Passwords do not match.');
      return;
    }
    setLoading(true);
    try {
      await register(form.student_id, form.password, form.confirm_password);
      navigate('/dashboard');
    } catch (err) {
      setError(err?.response?.data?.error || 'Registration failed. Try a different Student ID.');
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
          aria-labelledby="register-heading"
          className="glass-panel"
          style={{
            width: '100%',
            borderRadius: 'var(--radius-2xl)',
            padding: 'clamp(1.75rem, 5vw, 2.75rem) clamp(1.25rem, 5vw, 2.25rem)',
            position: 'relative',
            overflow: 'hidden',
          }}
        >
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
              Initialise Profile
            </p>
            <h1
              id="register-heading"
              style={{
                fontFamily: 'DM Serif Display, Newsreader, serif',
                fontSize: 'clamp(1.9rem, 6vw, 2.35rem)',
                textAlign: 'center',
                color: 'var(--primary)',
                marginBottom: '2rem',
              }}
            >
              Create Account
            </h1>

            <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
              <div style={{ display: 'flex', flexDirection: 'column' }}>
                <label htmlFor="register-student-id" className="label-sm" style={{ marginBottom: '0.5rem' }}>
                  Student ID
                </label>
                <input
                  id="register-student-id"
                  className="ghost-input"
                  type="text"
                  value={form.student_id}
                  onChange={(e) => setForm({ ...form, student_id: e.target.value })}
                  placeholder="Choose a unique student ID"
                  required
                  autoComplete="username"
                />
              </div>

              <div style={{ display: 'flex', flexDirection: 'column' }}>
                <label htmlFor="register-password" className="label-sm" style={{ marginBottom: '0.5rem' }}>
                  Password
                </label>
                <input
                  id="register-password"
                  className="ghost-input"
                  type="password"
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                  placeholder="••••••••"
                  required
                  autoComplete="new-password"
                />
              </div>

              <div style={{ display: 'flex', flexDirection: 'column' }}>
                <label htmlFor="register-confirm-password" className="label-sm" style={{ marginBottom: '0.5rem' }}>
                  Confirm Password
                </label>
                <input
                  id="register-confirm-password"
                  className="ghost-input"
                  type="password"
                  value={form.confirm_password}
                  onChange={(e) => setForm({ ...form, confirm_password: e.target.value })}
                  placeholder="••••••••"
                  required
                  autoComplete="new-password"
                />
              </div>

              {error && (
                <p className="msg-error" role="alert" style={{ textAlign: 'center', marginTop: 0 }}>
                  {error}
                </p>
              )}

              <button className="glow-button w-full" type="submit" disabled={loading} style={{ marginTop: '0.25rem' }}>
                {loading ? 'Creating Account…' : 'Create CogniSync Account'}
              </button>
            </form>

            <p style={{ textAlign: 'center', marginTop: '1.75rem', fontSize: '0.875rem', color: 'var(--on-surface-variant)' }}>
              Already have a profile?{' '}
              <Link to="/login" style={{ color: 'var(--secondary-fixed)', textDecoration: 'underline' }}>
                Sign in
              </Link>
            </p>
          </div>
        </section>
      </main>
    </div>
  );
}

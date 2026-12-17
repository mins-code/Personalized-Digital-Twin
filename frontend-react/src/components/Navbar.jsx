import { NavLink, useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';

const links = [
  { to: '/dashboard', label: 'Dashboard' },
  { to: '/log',       label: 'Study log' },
  { to: '/timetable', label: 'Timetable' },
  { to: '/commute',   label: 'Commute' },
  { to: '/quiz-setup',label: 'Study tools' },
  { to: '/simulator', label: 'What-if planner' },
  { to: '/analytics', label: 'Quiz progress' },
  { to: '/settings',  label: 'Settings' },
];

export default function Navbar() {
  const { isAuthenticated, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate('/');
  };

  return (
    <header className="navbar">
      <div className="navbar-inner">
        <NavLink to="/" className="navbar-brand" style={{ display: 'inline-flex', alignItems: 'center', gap: '0.5rem', fontFamily: 'Newsreader, serif', fontSize: '1.35rem', fontWeight: 600, letterSpacing: '-0.01em', color: 'var(--on-surface)' }}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="var(--tertiary-fixed)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <circle cx="9" cy="12" r="5" />
            <circle cx="15" cy="12" r="5" />
          </svg>
          <span>CogniSync</span>
        </NavLink>

        {isAuthenticated && (
          <nav className="navbar-links">
            {links.map(({ to, label }) => (
              <NavLink
                key={to}
                to={to}
                className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
              >
                {label}
              </NavLink>
            ))}
          </nav>
        )}

        <div className="flex gap-4 items-center">
          {isAuthenticated
            ? <button className="nav-logout" onClick={handleLogout}>Logout</button>
            : (
              <>
                <NavLink to="/login" className="nav-link">Sign In</NavLink>
                <NavLink to="/register" className="nav-link">Register</NavLink>
              </>
            )
          }
        </div>
      </div>
    </header>
  );
}


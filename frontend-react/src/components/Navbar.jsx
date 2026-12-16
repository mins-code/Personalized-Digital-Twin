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
        <NavLink to="/" className="navbar-brand"><span className="brand-mark">C</span><span>CogniSync</span></NavLink>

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


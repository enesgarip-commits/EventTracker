import { NavLink } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

const LINKS = [
  { to: '/events', label: 'My Events' },
  { to: '/groups', label: 'Groups' },
  { to: '/join', label: 'Join a group' },
];

export default function AppHeader({ title }) {
  const { logout } = useAuth();

  return (
    <header className="app-header">
      <nav className="app-nav" aria-label="Main">
        {LINKS.map((link) => (
          <NavLink key={link.to} to={link.to} className="app-nav-link">
            {link.label}
          </NavLink>
        ))}
      </nav>
      <div className="events-header">
        <h1>{title}</h1>
        <button type="button" className="btn-secondary" onClick={logout}>
          Log out
        </button>
      </div>
    </header>
  );
}

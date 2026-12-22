import { Link, NavLink } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { LogoMark } from './Icons';

const LINKS = [
  { to: '/events', label: 'My Events' },
  { to: '/groups', label: 'Groups' },
  { to: '/join', label: 'Join a group' },
];

// The top bar (app name, navigation, log out) and the page title. `actions`
// is shown next to the title, such as the "New event" button.
export default function AppHeader({ title, actions = null }) {
  const { user, logout } = useAuth();

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <Link to="/events" className="brand">
            <LogoMark />
            <span>EventTracker</span>
          </Link>
          <nav className="app-nav" aria-label="Main">
            {LINKS.map((link) => (
              <NavLink key={link.to} to={link.to} className="app-nav-link">
                {link.label}
              </NavLink>
            ))}
          </nav>
          <div className="topbar-user">
            {user?.name && <span className="user-name">{user.name}</span>}
            <button type="button" className="btn-ghost" onClick={logout}>
              Log out
            </button>
          </div>
        </div>
      </header>
      <div className="page-header">
        <h1>{title}</h1>
        {actions}
      </div>
    </>
  );
}

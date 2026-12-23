import { Link, NavLink, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { usePageTitle } from '../utils/usePageTitle';
import { LogoMark } from './Icons';

const LINKS = [
  { to: '/events', label: 'My Events' },
  { to: '/groups', label: 'Groups' },
  { to: '/help', label: 'Help' },
];

// The top bar (app name, navigation, account link) and the page title.
// `actions` is shown next to the title, such as the "New event" button.
// Without a user (only on the Help page) it links to the log-in page instead.
export default function AppHeader({ title, actions = null }) {
  const { user } = useAuth();
  const location = useLocation();
  usePageTitle(title);

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <Link to={user ? '/events' : '/'} className="brand">
            <LogoMark />
            <span>EventTracker</span>
          </Link>
          {user && (
            <nav className="app-nav" aria-label="Main">
              {LINKS.map((link) => (
                <NavLink key={link.to} to={link.to} className="app-nav-link">
                  {link.label}
                </NavLink>
              ))}
            </nav>
          )}
          <div className="topbar-user">
            {user ? (
              <NavLink to="/profile" className="account-link">
                <span className="account-name">{user.name || 'Account'}</span>
              </NavLink>
            ) : (
              <Link to="/login" state={location.state} className="account-link">
                Log in
              </Link>
            )}
          </div>
        </div>
      </header>
      <div className="page-header">
        <h1 tabIndex={-1}>{title}</h1>
        {actions}
      </div>
    </>
  );
}

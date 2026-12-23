import { Link, NavLink } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { usePageTitle } from '../utils/usePageTitle';
import { LogoMark } from './Icons';

const LINKS = [
  { to: '/events', label: 'My Events' },
  { to: '/groups', label: 'Groups' },
];

// The top bar (app name, navigation, account link) and the page title.
// `actions` is shown next to the title, such as the "New event" button.
export default function AppHeader({ title, actions = null }) {
  const { user } = useAuth();
  usePageTitle(title);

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
            <NavLink to="/profile" className="account-link">
              <span className="account-name">{user?.name || 'Account'}</span>
            </NavLink>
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

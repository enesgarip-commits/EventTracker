import { Link } from 'react-router-dom';
import { LogoMark } from '../components/Icons';
import { usePageTitle } from '../utils/usePageTitle';

const FEATURES = [
  ['Always up to date', 'See when an event is delayed, moved or canceled.'],
  ['One list', 'Every event from all your groups, sorted by day.'],
  ['Easy to join', 'Join a group with a passcode or an invite link.'],
];

export default function AuthLandingPage() {
  usePageTitle('');

  return (
    <main className="landing-page">
      <section className="landing-hero">
        <div className="landing-logo">
          <LogoMark />
        </div>
        <h1 tabIndex={-1} className="landing-title">
          EventTracker
        </h1>
        <p className="landing-tagline">
          Your group&apos;s events, with every change in one place.
        </p>
        <div className="landing-actions">
          <Link to="/login" className="btn-primary btn-block">
            Log in
          </Link>
          <Link to="/signup" className="btn-secondary btn-block">
            Sign up
          </Link>
          <Link to="/help" className="muted-link">
            Help
          </Link>
        </div>
      </section>
      <ul className="landing-features">
        {FEATURES.map(([title, text]) => (
          <li key={title}>
            <strong>{title}</strong>
            <span>{text}</span>
          </li>
        ))}
      </ul>
    </main>
  );
}

import { Link } from 'react-router-dom';

export default function AuthLandingPage() {
  return (
    <main className="landing-page">
      <div className="landing-actions">
        <Link to="/login" className="btn-primary landing-login-btn">
          log in
        </Link>
        <Link to="/signup" className="landing-signup-link">
          sign up
        </Link>
      </div>
    </main>
  );
}

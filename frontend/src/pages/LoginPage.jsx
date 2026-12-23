import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import ActionButton from '../components/ActionButton';
import { LogoMark } from '../components/Icons';
import { useAuth } from '../context/AuthContext';
import { afterLoginPath } from '../utils/afterLogin';
import { usePageTitle } from '../utils/usePageTitle';

export default function LoginPage() {
  usePageTitle('Log in');
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      await login(email.trim(), password);
      navigate(afterLoginPath(location), { replace: true });
    } catch (err) {
      setError(err.message || 'Unable to log in.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="auth-page">
      <Link to="/" className="auth-brand">
        <LogoMark />
        <span>EventTracker</span>
      </Link>
      <section className="auth-card" aria-labelledby="login-heading">
        <h1 id="login-heading" tabIndex={-1} className="auth-title">
          Log in
        </h1>

        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}

        <form onSubmit={handleSubmit} className="auth-form">
          <label className="field">
            <span>Email</span>
            <input
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@university.edu"
            />
          </label>

          <label className="field">
            <span>Password</span>
            <input
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>

          <ActionButton
            type="submit"
            className="btn-primary btn-block"
            inactive={submitting}
          >
            {submitting ? 'Logging in…' : 'Log in'}
          </ActionButton>
        </form>

        <div className="auth-footer">
          <Link to="/signup" state={location.state} className="text-link">
            Sign up
          </Link>
          <Link to="/help" state={location.state} className="muted-link">
            Help
          </Link>
          <Link to="/" className="muted-link">
            Back
          </Link>
        </div>
      </section>
    </main>
  );
}

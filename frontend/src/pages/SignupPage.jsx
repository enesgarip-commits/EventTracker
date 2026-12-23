import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import ActionButton from '../components/ActionButton';
import { LogoMark } from '../components/Icons';
import { useAuth } from '../context/AuthContext';
import { afterLoginPath } from '../utils/afterLogin';
import { usePageTitle } from '../utils/usePageTitle';

function validatePassword(password) {
  if (password.length < 8) {
    return 'Password must be at least 8 characters.';
  }
  if (!/[A-Za-z]/.test(password) || !/\d/.test(password)) {
    return 'Password must include at least one letter and one number.';
  }
  return '';
}

export default function SignupPage() {
  usePageTitle('Sign up');
  const { signup } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    setError('');

    const passwordError = validatePassword(password);
    if (passwordError) {
      setError(passwordError);
      return;
    }

    setSubmitting(true);
    try {
      await signup(name.trim(), email.trim(), password);
      navigate(afterLoginPath(location), { replace: true });
    } catch (err) {
      setError(err.message || 'Unable to sign up.');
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
      <section className="auth-card" aria-labelledby="signup-heading">
        <h1 id="signup-heading" tabIndex={-1} className="auth-title">
          Sign up
        </h1>

        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}

        <form onSubmit={handleSubmit} className="auth-form">
          <label className="field">
            <span>Name</span>
            <input
              type="text"
              required
              maxLength={100}
              autoComplete="name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Your name"
            />
          </label>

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
              minLength={8}
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="8+ chars, a letter and a number"
            />
          </label>

          <ActionButton
            type="submit"
            className="btn-primary btn-block"
            inactive={submitting}
          >
            {submitting ? 'Creating account…' : 'Sign up'}
          </ActionButton>
        </form>

        <div className="auth-footer">
          <Link to="/login" state={location.state} className="text-link">
            Log in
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

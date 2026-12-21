import { useState } from 'react';
import { Link } from 'react-router-dom';
import { joinGroupRequest } from '../api/client';
import AppHeader from '../components/AppHeader';

const PASSCODE_LENGTH = 6;

export default function JoinGroupPage() {
  const [passcode, setPasscode] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [joined, setJoined] = useState(null);

  async function handleSubmit(event) {
    event.preventDefault();
    setError('');
    setJoined(null);
    setSubmitting(true);
    try {
      setJoined(await joinGroupRequest({ passcode: passcode.trim() }));
      setPasscode('');
    } catch (err) {
      setError(err.message || 'Unable to join the group.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="events-page">
      <AppHeader title="Join a group" />

      <section className="card" aria-labelledby="join-heading">
        <h2 id="join-heading" className="card-title">
          Enter the passcode
        </h2>
        <p className="events-empty">
          Ask the group's organizer for the 6-character passcode.
        </p>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        {joined && (
          <p className="form-success" role="status">
            You joined <strong>{joined.name}</strong>.{' '}
            <Link to="/groups">See your groups</Link>
          </p>
        )}
        <form onSubmit={handleSubmit} className="inline-form">
          <label className="field inline-field">
            <span>Passcode</span>
            <input
              required
              minLength={PASSCODE_LENGTH}
              maxLength={PASSCODE_LENGTH}
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              className="passcode-input"
              value={passcode}
              onChange={(e) => setPasscode(e.target.value.toUpperCase())}
              placeholder="ABC123"
            />
          </label>
          <button type="submit" className="btn-primary" disabled={submitting}>
            {submitting ? 'Joining…' : 'Join'}
          </button>
        </form>
      </section>
    </main>
  );
}

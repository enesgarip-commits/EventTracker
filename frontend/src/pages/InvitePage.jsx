import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { joinGroupRequest } from '../api/client';
import AppHeader from '../components/AppHeader';

// Opened from an invite link (FR-7). Users who are not logged in are sent to
// log in first and come back here afterwards.
export default function InvitePage() {
  const { token } = useParams();
  const [group, setGroup] = useState(null);
  const [error, setError] = useState('');
  const started = useRef(false);

  useEffect(() => {
    // React's StrictMode runs effects twice in development; join only once.
    if (started.current) {
      return;
    }
    started.current = true;
    joinGroupRequest({ inviteToken: token })
      .then(setGroup)
      .catch((err) => setError(err.message || 'Unable to join the group.'));
  }, [token]);

  return (
    <main className="events-page">
      <AppHeader title="Invite" />
      <section className="card" aria-live="polite">
        {!group && !error && <p className="events-empty">Joining the group…</p>}
        {group && (
          <p className="form-success" role="status">
            You are now a member of <strong>{group.name}</strong>.{' '}
            <Link to="/groups">See your groups</Link>
          </p>
        )}
        {error && (
          <>
            <p className="form-error" role="alert">
              {error}. The link may be old: ask the organizer for a new one.
            </p>
            <Link to="/groups#join-group" className="text-link">
              Join with a passcode instead
            </Link>
          </>
        )}
      </section>
    </main>
  );
}

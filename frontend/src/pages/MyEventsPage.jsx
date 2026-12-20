import { useAuth } from '../context/AuthContext';

export default function MyEventsPage() {
  const { user, logout } = useAuth();

  return (
    <main className="events-page">
      <header className="events-header">
        <h1>My Events</h1>
        <button type="button" className="btn-secondary" onClick={logout}>
          Log out
        </button>
      </header>
      <p className="events-empty">
        Signed in as <strong>{user?.name}</strong> ({user?.email}).
      </p>
    </main>
  );
}

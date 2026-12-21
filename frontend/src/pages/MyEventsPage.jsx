import { Link } from 'react-router-dom';
import AppHeader from '../components/AppHeader';
import { useAuth } from '../context/AuthContext';

export default function MyEventsPage() {
  const { user } = useAuth();

  return (
    <main className="events-page">
      <AppHeader title="My Events" />
      <p className="events-empty">
        Signed in as <strong>{user?.name}</strong> ({user?.email}).
      </p>
      <p className="events-empty">
        Events will appear here soon. Meanwhile,{' '}
        <Link to="/groups">create a group</Link> or{' '}
        <Link to="/join">join one with a passcode</Link>.
      </p>
    </main>
  );
}

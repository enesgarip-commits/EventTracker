import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
} from 'react-router-dom';
import RouteFocus from './components/RouteFocus';
import { AuthProvider, useAuth } from './context/AuthContext';
import AuthLandingPage from './pages/AuthLandingPage';
import LoginPage from './pages/LoginPage';
import SignupPage from './pages/SignupPage';
import MyEventsPage from './pages/MyEventsPage';
import EventDetailPage from './pages/EventDetailPage';
import EventFormPage from './pages/EventFormPage';
import GroupsPage from './pages/GroupsPage';
import HelpPage from './pages/HelpPage';
import ProfilePage from './pages/ProfilePage';
import InvitePage from './pages/InvitePage';
import { afterLoginPath } from './utils/afterLogin';

function PublicOnlyRoute({ children }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) {
    return null;
  }
  return user ? <Navigate to={afterLoginPath(location)} replace /> : children;
}

function ProtectedRoute({ children }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) {
    return null;
  }
  if (user) {
    return children;
  }
  // Log in first, then come back here (an invite link then joins, FR-7).
  const from = location.pathname + location.search;
  return <Navigate to="/login" replace state={{ from }} />;
}

function protectedRoute(path, page) {
  return (
    <Route path={path} element={<ProtectedRoute>{page}</ProtectedRoute>} />
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route
            path="/"
            element={
              <PublicOnlyRoute>
                <AuthLandingPage />
              </PublicOnlyRoute>
            }
          />
          <Route
            path="/login"
            element={
              <PublicOnlyRoute>
                <LoginPage />
              </PublicOnlyRoute>
            }
          />
          <Route
            path="/signup"
            element={
              <PublicOnlyRoute>
                <SignupPage />
              </PublicOnlyRoute>
            }
          />
          <Route
            path="/events"
            element={
              <ProtectedRoute>
                <MyEventsPage />
              </ProtectedRoute>
            }
          />
          {protectedRoute('/events/new', <EventFormPage />)}
          {protectedRoute('/events/:eventId', <EventDetailPage />)}
          {protectedRoute('/events/:eventId/edit', <EventFormPage />)}
          {protectedRoute('/groups', <GroupsPage />)}
          {protectedRoute('/profile', <ProfilePage />)}
          <Route path="/help" element={<HelpPage />} />
          <Route
            path="/join"
            element={<Navigate to="/groups#join-group" replace />}
          />
          {protectedRoute('/invite/:token', <InvitePage />)}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        <RouteFocus />
      </BrowserRouter>
    </AuthProvider>
  );
}

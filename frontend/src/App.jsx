import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
} from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import AuthLandingPage from './pages/AuthLandingPage';
import LoginPage from './pages/LoginPage';
import SignupPage from './pages/SignupPage';
import MyEventsPage from './pages/MyEventsPage';
import GroupsPage from './pages/GroupsPage';
import JoinGroupPage from './pages/JoinGroupPage';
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
  // An invite link goes through log in and then comes back to join (FR-7).
  return location.pathname.startsWith('/invite/') ? (
    <Navigate to="/login" replace state={{ from: location.pathname }} />
  ) : (
    <Navigate to="/" replace />
  );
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
          {protectedRoute('/groups', <GroupsPage />)}
          {protectedRoute('/join', <JoinGroupPage />)}
          {protectedRoute('/invite/:token', <InvitePage />)}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

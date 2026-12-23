import { createContext, useContext, useEffect, useState } from 'react';
import {
  getMeRequest,
  getStoredToken,
  loginRequest,
  setSessionExpiredHandler,
  setStoredToken,
  signupRequest,
} from '../api/client';
import ConnectionProblem from '../components/ConnectionProblem';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(() => Boolean(getStoredToken()));
  const [unreachable, setUnreachable] = useState(false);
  const [attempt, setAttempt] = useState(0);

  // Any request that gets a 401 for our token logs the user out (#8).
  useEffect(() => {
    setSessionExpiredHandler(() => setUser(null));
  }, []);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      return;
    }

    let cancelled = false;
    getMeRequest()
      .then((me) => {
        if (!cancelled) {
          setUser(me);
        }
      })
      .catch((err) => {
        // After a 401 the API client has already logged the user out. Any
        // other error says nothing about the token, so keep it.
        if (!cancelled) {
          setUnreachable(err.status !== 401);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [attempt]);

  function retry() {
    setUnreachable(false);
    setLoading(true);
    setAttempt((n) => n + 1);
  }

  async function login(email, password) {
    const { access_token: token } = await loginRequest(email, password);
    setStoredToken(token);
    const me = await getMeRequest();
    setUser(me);
    return me;
  }

  async function signup(name, email, password) {
    const { access_token: token } = await signupRequest(name, email, password);
    setStoredToken(token);
    const me = await getMeRequest();
    setUser(me);
    return me;
  }

  function logout() {
    setStoredToken(null);
    setUser(null);
  }

  return (
    <AuthContext.Provider
      value={{ user, setUser, loading, login, signup, logout }}
    >
      {unreachable ? <ConnectionProblem onRetry={retry} /> : children}
    </AuthContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider');
  }
  return ctx;
}

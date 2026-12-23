import { createContext, useContext, useEffect, useState } from 'react';
import {
  getMeRequest,
  getStoredToken,
  loginRequest,
  setSessionExpiredHandler,
  setStoredToken,
  signupRequest,
} from '../api/client';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(() => Boolean(getStoredToken()));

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
      .catch(() => {
        if (!cancelled) {
          setStoredToken(null);
          setUser(null);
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
  }, []);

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
      {children}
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

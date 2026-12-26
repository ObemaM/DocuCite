import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { api } from '../api/endpoints';
import { setAuthToken, setUnauthorizedHandler } from '../api/http';
import type { Credentials, Health, Session, User } from '../types/api';

interface AuthContextValue {
  user: User | null;
  expiresAt: string | null;
  health: Health | null;
  healthError: boolean;
  sessionExpiredNotice: boolean;
  login: (credentials: Credentials) => Promise<Session>;
  logout: () => Promise<void>;
  refreshHealth: () => Promise<void>;
  clearExpiredNotice: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [expiresAt, setExpiresAt] = useState<string | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [healthError, setHealthError] = useState(false);
  const [sessionExpiredNotice, setSessionExpiredNotice] = useState(false);

  const refreshHealth = useCallback(async () => {
    try {
      const h = await api.health();
      setHealth(h);
      setHealthError(false);
    } catch {
      setHealth(null);
      setHealthError(true);
    }
  }, []);

  useEffect(() => {
    void refreshHealth();
    setUnauthorizedHandler(() => {
      setAuthToken(null);
      setUser(null);
      setExpiresAt(null);
      setSessionExpiredNotice(true);
    });
    return () => setUnauthorizedHandler(null);
  }, [refreshHealth]);

  const login = useCallback(async (credentials: Credentials) => {
    const session = await api.login({
      email: credentials.email.trim(),
      password: credentials.password,
    });
    setAuthToken(session.access_token);
    setUser(session.user);
    setExpiresAt(session.expires_at);
    setSessionExpiredNotice(false);
    return session;
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } catch {
      // Even if token already expired, clear local state
    } finally {
      setAuthToken(null);
      setUser(null);
      setExpiresAt(null);
      setSessionExpiredNotice(false);
    }
  }, []);

  const clearExpiredNotice = useCallback(() => setSessionExpiredNotice(false), []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      expiresAt,
      health,
      healthError,
      sessionExpiredNotice,
      login,
      logout,
      refreshHealth,
      clearExpiredNotice,
    }),
    [
      user,
      expiresAt,
      health,
      healthError,
      sessionExpiredNotice,
      login,
      logout,
      refreshHealth,
      clearExpiredNotice,
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}

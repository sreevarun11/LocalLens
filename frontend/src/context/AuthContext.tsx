import React, { createContext, useContext, useState, useEffect } from 'react';
import { api } from '../services/api';

export interface User {
  id: string;
  username?: string;
  email?: string;
  display_name: string;
  is_admin?: boolean;
  auth_provider?: 'google' | 'linked' | 'local';
  is_email_verified: boolean;
  created_at: string;
}

export interface UserCredits {
  credits_remaining: number | null;
  credits_used: number | null;
  can_generate_report: boolean;
}

interface AuthContextType {
  user: User | null;
  credits: UserCredits | null;
  token: string | null;
  isAuthenticated: boolean;
  isEmailVerified: boolean;
  canSimulateVerification: boolean;
  isLoading: boolean;
  loginWithGoogle: (credential: string, currentPassword?: string) => Promise<void>;
  login: (usernameOrEmail: string, password: string) => Promise<void>;
  register: (usernameOrEmail: string, password: string, displayName?: string, email?: string) => Promise<string[] | undefined>;
  logout: () => void;
  verifyEmailSimulate: () => Promise<void>;
  resendVerification: () => Promise<string>;
  refreshCredits: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [credits, setCredits] = useState<UserCredits | null>(null);
  const [token, setToken] = useState<string | null>(localStorage.getItem('locallens_token'));
  const [canSimulateVerification, setCanSimulateVerification] = useState<boolean>(!import.meta.env.PROD);
  const [isLoading, setIsLoading] = useState<boolean>(true);

  // Initial user load if token present
  useEffect(() => {
    if (!token) {
      setIsLoading(false);
      return;
    }

    let active = true;
    api.getMe()
      .then((data) => {
        if (!active) return;
        setUser(data.user);
        setCredits(data.credits);
        if (!data.user?.is_email_verified && !import.meta.env.PROD) {
          api.getHealth()
            .then((h) => {
              if (h?.environment === 'production') {
                setCanSimulateVerification(false);
              }
            })
            .catch(() => {});
        }
      })
      .catch(() => {
        if (!active || localStorage.getItem('locallens_token') !== token) return;
        // A stale response must not clear a newer Google or password session.
        localStorage.removeItem('locallens_token');
        setToken(null);
        setUser(null);
        setCredits(null);
      })
      .finally(() => { if (active) setIsLoading(false); });
    return () => { active = false; };
  }, [token]);

  const loginWithGoogle = async (credential: string, currentPassword?: string) => {
    const data = await api.loginWithGoogle(credential, currentPassword);
    localStorage.setItem('locallens_token', data.access_token);
    setToken(data.access_token);
    setUser(data.user);
    setCredits(data.credits);
  };

  const login = async (email: string, password: string) => {
    setIsLoading(true);
    try {
      const data = await api.login(email, password);
      localStorage.setItem('locallens_token', data.access_token);
      setToken(data.access_token);
      setUser(data.user);
      try {
        const creds = await api.getCredits();
        setCredits(creds);
      } catch (err) {
        console.warn('Credits load deferred:', err);
      }
    } finally {
      setIsLoading(false);
    }
  };

  const register = async (usernameOrEmail: string, password: string, displayName?: string, email?: string) => {
    setIsLoading(true);
    try {
      const data = await api.register(usernameOrEmail, password, displayName, email);
      localStorage.setItem('locallens_token', data.access_token);
      setToken(data.access_token);
      setUser(data.user);
      try {
        const creds = await api.getCredits();
        setCredits(creds);
      } catch (err) {
        console.warn('Credits load deferred:', err);
      }
      return data.recovery_codes as string[] | undefined;
    } finally {
      setIsLoading(false);
    }
  };

  const logout = () => {
    if (token) {
      api.logout().catch(() => {});
    }
    localStorage.removeItem('locallens_token');
    setToken(null);
    setUser(null);
    setCredits(null);
  };

  const verifyEmailSimulate = async () => {
    const res = await api.verifyEmailSimulate();
    if (res.access_token) {
      localStorage.setItem('locallens_token', res.access_token);
      setToken(res.access_token);
    }
    setUser(res.user);
    setCredits(res.credits);
  };

  const resendVerification = async (): Promise<string> => {
    const res = await api.resendVerification();
    return res.message;
  };

  const refreshCredits = async () => {
    if (!token) return;
    try {
      const creds = await api.getCredits();
      setCredits(creds);
    } catch (e) {
      console.error('Failed to refresh credits:', e);
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        credits,
        token,
        isAuthenticated: !!user,
        isEmailVerified: !!user?.is_email_verified,
        canSimulateVerification,
        isLoading,
        login,
        loginWithGoogle,
        register,
        logout,
        verifyEmailSimulate,
        resendVerification,
        refreshCredits
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};

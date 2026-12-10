import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, REFRESH_STORAGE_KEY, TOKEN_STORAGE_KEY } from "../services/api";
import type { User } from "../types";

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (payload: { email: string; password: string; full_name: string; phone?: string }) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshUser = useCallback(async () => {
    const token = localStorage.getItem(TOKEN_STORAGE_KEY);
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const res = await api.get<User>("/api/auth/me");
      setUser(res.data);
    } catch {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
      localStorage.removeItem(REFRESH_STORAGE_KEY);
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshUser();
  }, [refreshUser]);

  const login = async (email: string, password: string) => {
    const res = await api.post("/api/auth/login", { email, password });
    localStorage.setItem(TOKEN_STORAGE_KEY, res.data.access_token);
    localStorage.setItem(REFRESH_STORAGE_KEY, res.data.refresh_token);
    setUser(res.data.user);
  };

  const register = async (payload: { email: string; password: string; full_name: string; phone?: string }) => {
    const res = await api.post("/api/auth/register", payload);
    localStorage.setItem(TOKEN_STORAGE_KEY, res.data.access_token);
    localStorage.setItem(REFRESH_STORAGE_KEY, res.data.refresh_token);
    setUser(res.data.user);
  };

  const logout = async () => {
    const refreshToken = localStorage.getItem(REFRESH_STORAGE_KEY);
    try {
      await api.post("/api/auth/logout", { refresh_token: refreshToken });
    } catch {
      // Ignore logout network error when clearing local session
    } finally {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
      localStorage.removeItem(REFRESH_STORAGE_KEY);
      setUser(null);
    }
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}

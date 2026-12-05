import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { authApi, clearSession, getStoredToken, type UserProfile } from "../lib/api";

export type RoleMode = "faculty" | "mentor";
const ROLE_MODE_KEY = "coursecraft_active_role";

interface AuthContextValue {
  user: UserProfile | null;
  loading: boolean;
  hasFacultyRole: boolean;
  hasMentorRole: boolean;
  isDualRole: boolean;
  isMentorOnly: boolean;
  activeRole: RoleMode;
  setActiveRole: (mode: RoleMode) => void;
  refreshUser: () => Promise<UserProfile | null>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [preferredMode, setPreferredMode] = useState<RoleMode>(() => {
    const saved = localStorage.getItem(ROLE_MODE_KEY);
    return saved === "mentor" ? "mentor" : "faculty";
  });

  const refreshUser = async (): Promise<UserProfile | null> => {
    const token = getStoredToken();
    if (!token) {
      setUser(null);
      setLoading(false);
      return null;
    }

    setLoading(true);
    try {
      const profile = await authApi.me();
      setUser(profile);
      return profile;
    } catch {
      clearSession();
      setUser(null);
      return null;
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void refreshUser();
  }, []);

  const roles = user?.roles ?? [];
  const hasMentorRole = roles.includes("cluster_mentor");
  const hasFacultyRole = roles.includes("faculty") || (!hasMentorRole && Boolean(user));
  const isDualRole = hasFacultyRole && hasMentorRole;
  const isMentorOnly = hasMentorRole && !hasFacultyRole;

  const activeRole: RoleMode = useMemo(() => {
    if (isMentorOnly) return "mentor";
    if (!hasMentorRole) return "faculty";
    return preferredMode;
  }, [hasMentorRole, isMentorOnly, preferredMode]);

  const setActiveRole = (mode: RoleMode) => {
    if (mode === "mentor" && !hasMentorRole) return;
    if (mode === "faculty" && isMentorOnly) return;
    setPreferredMode(mode);
    localStorage.setItem(ROLE_MODE_KEY, mode);
  };

  const logout = () => {
    clearSession();
    localStorage.removeItem(ROLE_MODE_KEY);
    setUser(null);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        hasFacultyRole,
        hasMentorRole,
        isDualRole,
        isMentorOnly,
        activeRole,
        setActiveRole,
        refreshUser,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}

import {
  createContext, useContext, useState, useCallback,
  useEffect, useRef, type ReactNode,
} from "react";
import {
  login as apiLogin,
  logout as apiLogout,
  register as apiRegister,
  resetPassword as apiResetPassword,
  getMe,
  type AppUser,
} from "@/services/auth";
import { verifyMfaLogin } from "@/services/mfa";
import { hasSession, getRefreshToken, clearTokens } from "@/services/client";
import { API_ORIGIN } from "@/lib/api-base";

// The backend's AppUser shape has no `name`/`avatar` fields (it has
// first_name/last_name/full_name and avatar_url instead) — but every
// consumer of `useAuth().user` in this app (AuthNavbar, Dashboard, ForYou,
// Settings) reads a convenience `.name` field computed from those parts.
// `normalizeUser()` below has always computed this at runtime; this type
// makes that real, existing behavior visible to the type checker instead
// of silently widening `user` to `any`.
export type NormalizedUser = AppUser & { name: string; avatar: string };

interface AuthContextValue {
  user: NormalizedUser | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  signIn: (email: string, password: string) => Promise<NormalizedUser>;
  completeMfaSignIn: (mfaToken: string, code: string) => Promise<NormalizedUser>;
  signUp: (email: string, password: string, firstName: string, lastName: string, accountType?: "individual" | "company", invite?: string) => Promise<NormalizedUser>;
  signInWithGoogle: () => Promise<void>;
  signOut: () => Promise<void>;
  resetPassword: (email: string) => Promise<{ error: Error | null }>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<NormalizedUser | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const initialized = useRef(false);

  const normalizeUser = (u: AppUser & Partial<{ name: string; avatar: string }>): NormalizedUser => {
    return {
      ...u,
      name:
        u.name ||
        `${u.first_name || ""} ${u.last_name || ""}`.trim() ||
        "User",
      avatar: u.avatar || "/default-avatar.png",
    };
  };

  useEffect(() => {
    if (initialized.current) return;
    initialized.current = true;

    if (!hasSession()) {
      setIsLoading(false);
      return;
    }

    getMe()
      .then((u) => setUser(normalizeUser(u)))
      .catch(() => clearTokens())
      .finally(() => setIsLoading(false));
  }, []);

  useEffect(() => {
    const handler = () => {
      setUser(null);
      clearTokens();
    };
    window.addEventListener("auth:logout", handler);
    return () => window.removeEventListener("auth:logout", handler);
  }, []);

  const signIn = useCallback(async (email: string, password: string) => {
    const data = await apiLogin(email, password);
    const u = normalizeUser(data.user);
    setUser(u);
    return u; // return so callers can route by role immediately
  }, []);

  const completeMfaSignIn = useCallback(async (mfaToken: string, code: string) => {
    const data = await verifyMfaLogin(mfaToken, code);
    if (data.recovery_low) window.dispatchEvent(new CustomEvent("auth:recovery-low", { detail: { left: data.recovery_codes_left } }));
    const u = normalizeUser(data.user);
    setUser(u);
    return u;
  }, []);

  const signUp = useCallback(async (
    email: string, password: string, firstName: string, lastName: string,
    accountType: "individual" | "company" = "individual", invite?: string,
  ) => {
    const data = await apiRegister(email, password, password, firstName, lastName, accountType, invite);
    const u = normalizeUser(data.user);
    setUser(u);
    return u; // role is already correct from the backend (employer for company)
  }, []);

  const signInWithGoogle = useCallback(async () => {
    const base = API_ORIGIN;
    window.location.href = `${base}/accounts/google/login/`;
  }, []);

  const signOut = useCallback(async () => {
    const refresh = getRefreshToken() ?? "";
    await apiLogout(refresh);
    setUser(null);
  }, []);

  const resetPassword = useCallback(async (email: string) => {
    try {
      await apiResetPassword(email);
      return { error: null };
    } catch (e) {
      return { error: e instanceof Error ? e : new Error(String(e)) };
    }
  }, []);

  const refreshUser = useCallback(async () => {
    try {
      const u = await getMe();
      setUser(normalizeUser(u)); // ✅ FIX
    } catch {
      setUser(null);
      clearTokens();
    }
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated: !!user,
        isLoading,
        signIn,
        completeMfaSignIn,
        signUp,
        signInWithGoogle,
        signOut,
        resetPassword,
        refreshUser,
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

export type { AppUser };
import { useEffect } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "@/hooks/use-auth";
import { useTheme } from "@/hooks/use-theme";
import type { AppUser } from "@/services/auth";
import { roleHome } from "@/lib/role-routing";

type Role = AppUser["role"];

interface RequireRoleProps {
  children: React.ReactNode;
  allowed: Role[];
  /** Which audience the page belongs to, for the message shown on the way out. */
  audience?: "employer" | "candidate" | "admin";
}

/** Sends a wrong-role user to their own home and says why, once, in the page language. */
function WrongRoleRedirect({ to, audience }: { to: string; audience: RequireRoleProps["audience"] }) {
  const { lang } = useTheme();
  useEffect(() => {
    // The guard sits in the main chunk; the strings and the toast library load only when someone is redirected.
    // Fire and forget: this component unmounts as soon as the redirect happens, the notice must still show.
    Promise.all([import("./role-guard-copy"), import("sonner")]).then(
      ([strings, sonner]) => {
        const t = lang === "ar" ? strings.roleGuardCopy.ar : strings.roleGuardCopy.en;
        const message = audience === "employer" ? t.employerOnly : audience === "candidate" ? t.candidateOnly : t.notForYou;
        sonner.toast(message, { id: "wrong-role" });
      },
    );
  }, [audience, lang]);
  return <Navigate to={to} replace state={{ wrongRole: audience ?? true }} />;
}

export function RequireRole({ children, allowed, audience }: RequireRoleProps) {
  const { user, isAuthenticated, isLoading } = useAuth();
  const location = useLocation();

  if (isLoading) return null;

  if (!isAuthenticated) {
    const from = `${location.pathname}${location.search}`;
    return <Navigate to="/login" state={{ from }} replace />;
  }

  if (!user || !allowed.includes(user.role)) {
    // Send a wrong-role user to their OWN home rather than a generic list.
    return <WrongRoleRedirect to={roleHome(user?.role)} audience={audience} />;
  }

  return <>{children}</>;
}

export function RequireAdmin({ children }: { children: React.ReactNode }) {
  return <RequireRole allowed={["admin"]} audience="admin">{children}</RequireRole>;
}

export function RequireEmployer({ children }: { children: React.ReactNode }) {
  return <RequireRole allowed={["employer", "admin"]} audience="employer">{children}</RequireRole>;
}

/** Candidate-only pages (CV builder, daily picks on the candidate dashboard). Employers go to their own home. */
export function RequireCandidate({ children }: { children: React.ReactNode }) {
  return <RequireRole allowed={["user", "jobseeker", "admin"]} audience="candidate">{children}</RequireRole>;
}

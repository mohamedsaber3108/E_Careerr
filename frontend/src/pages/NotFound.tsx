import { useLocation, useNavigate } from "react-router-dom";
import { useEffect } from "react";
import { apiRequest } from "@/services/client";
import { usePublicSwitch } from "@/hooks/use-public-switch";

interface RedirectHit {
  source: string;
  target: string;
  status_code: number;
}

/** A target is followed only when it stays on this site (one leading slash, no backslash). */
export function isSiteTarget(target: unknown): target is string {
  return typeof target === "string" && target.startsWith("/") && !target.startsWith("//") && !target.includes("\\");
}

const NotFound = () => {
  const location = useLocation();
  const navigate = useNavigate();
  const redirectsOn = usePublicSwitch("redirects_manager");

  // P01: when the redirect manager is on, a missed route asks the server whether an admin set a redirect for it.
  useEffect(() => {
    if (!redirectsOn) return;
    let alive = true;
    apiRequest<{ redirects: RedirectHit[] }>("/core/redirects/", { params: { path: location.pathname }, auth: false })
      .then((d) => {
        const hit = d?.redirects?.[0];
        if (alive && hit && isSiteTarget(hit.target) && hit.target !== location.pathname) {
          navigate(hit.target, { replace: true });
        }
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [redirectsOn, location.pathname, navigate]);

  useEffect(() => {
    console.error("404 Error: User attempted to access non-existent route:", location.pathname);
  }, [location.pathname]);

  return (
    <div className="flex min-h-screen items-center justify-center bg-muted">
      <div className="text-center">
        <h1 className="mb-4 text-4xl font-bold">404</h1>
        <p className="mb-4 text-xl text-muted-foreground">Oops! Page not found</p>
        <a href="/" className="text-primary underline hover:text-primary/90">
          Return to Home
        </a>
      </div>
    </div>
  );
};

export default NotFound;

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

import { errorPageDir, errorPageText, getErrorPageLang } from "@/lib/error-pages";


const NotFound = () => {
  const location = useLocation();
  const lang = getErrorPageLang();
  const t = errorPageText(lang);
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
    <div dir={errorPageDir(lang)} lang={lang} className="flex min-h-screen items-center justify-center bg-muted px-4">
      <main className="text-center" role="main">
        <p className="mb-2 text-6xl font-bold text-primary" aria-hidden="true">404</p>
        <h1 className="mb-3 text-2xl font-semibold">{t.notFoundTitle}</h1>
        <p className="mb-6 max-w-md text-muted-foreground">{t.notFoundBody}</p>
        <div className="flex flex-col items-center justify-center gap-3 sm:flex-row">
          <a href="/" className="rounded-md bg-primary px-5 py-2 text-primary-foreground hover:bg-primary/90">
            {t.goHome}
          </a>
          <a href="/jobs" className="text-primary underline hover:text-primary/90">
            {t.browseJobs}
          </a>
        </div>
      </main>
    </div>
  );
};

export default NotFound;

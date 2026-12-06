import { useLocation } from "react-router-dom";
import { useEffect } from "react";
import { errorPageDir, errorPageText, getErrorPageLang } from "@/lib/error-pages";

const NotFound = () => {
  const location = useLocation();
  const lang = getErrorPageLang();
  const t = errorPageText(lang);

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

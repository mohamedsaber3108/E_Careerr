import { useTranslation } from "react-i18next";
import { useEffect, useRef, useState } from "react";
import { usePageMeta } from "@/hooks/use-seo";
import { authFetch } from "@/services/client";

const API_ORIGIN = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

type State = "loading" | "ready" | "denied" | "error";

/**
 * Staff-only API documentation. The schema comes from /api/schema/ with the
 * signed-in user's token, so the backend decides who may read it (staff with
 * MFA when DEBUG is off). The old public /openapi.yaml was removed.
 */
export default function ApiDocs() {
  const { t } = useTranslation();
  usePageMeta("API Documentation", "USAM Careers API — OpenAPI 3.0 interactive documentation.");
  const containerRef = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<State>("loading");

  useEffect(() => {
    let cancelled = false;
    let link: HTMLLinkElement | null = null;
    let script: HTMLScriptElement | null = null;

    (async () => {
      let spec: unknown;
      try {
        const res = await authFetch(`${API_ORIGIN}/api/schema/?format=json`, {
          headers: { Accept: "application/json" },
        });
        if (res.status === 401 || res.status === 403) {
          if (!cancelled) setState("denied");
          return;
        }
        if (!res.ok) throw new Error(String(res.status));
        spec = await res.json();
      } catch {
        if (!cancelled) setState("error");
        return;
      }
      if (cancelled) return;
      setState("ready");

      link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui.css";
      document.head.appendChild(link);

      script = document.createElement("script");
      script.src = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui-bundle.js";
      script.onload = () => {
        const w = window as unknown as { SwaggerUIBundle?: any };
        if (containerRef.current && w.SwaggerUIBundle) {
          w.SwaggerUIBundle({
            spec,
            dom_id: "#swagger-ui",
            deepLinking: true,
            presets: [w.SwaggerUIBundle.presets.apis, w.SwaggerUIBundle.SwaggerUIStandalonePreset],
            layout: "BaseLayout",
            defaultModelsExpandDepth: 2,
            defaultModelExpandDepth: 2,
            docExpansion: "list",
            filter: true,
            tryItOutEnabled: false,
          });
        }
      };
      document.body.appendChild(script);
    })();

    return () => {
      cancelled = true;
      if (link && link.parentNode) link.parentNode.removeChild(link);
      if (script && script.parentNode) script.parentNode.removeChild(script);
    };
  }, []);

  if (state === "denied") {
    return (
      <div role="alert" className="min-h-screen p-8 text-sm">
        {t("apiDocs.denied", { defaultValue: "The API documentation is for staff accounts that signed in with two-step verification." })}
      </div>
    );
  }
  if (state === "error") {
    return (
      <div role="alert" className="min-h-screen p-8 text-sm">
        {t("apiDocs.error", { defaultValue: "The API documentation could not be loaded. Try again later." })}
      </div>
    );
  }
  return (
    <div className="min-h-screen bg-white">
      {state === "loading" && <p role="status" className="p-8 text-sm">Loading…</p>}
      <div id="swagger-ui" ref={containerRef} />
    </div>
  );
}

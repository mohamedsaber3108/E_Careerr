import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { WifiOff } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useTheme, type Theme } from "@/hooks/use-theme";
import { ApiError } from "@/services/client";
import { getPreferences, savePreferences, type ThemeChoice } from "@/services/adminPreferences";

const THEME_CHOICE_KEY = "admin-console-theme-choice";

export function resolveTheme(choice: ThemeChoice): Theme {
  if (choice !== "system") return choice;
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

/**
 * P01: language, theme and sidebar saved on the server per staff user, loaded when the console starts.
 * When the switch is off (the call is refused) nothing is saved or loaded and the browser's own storage rules.
 */
export function useConsolePreferences(setCollapsed: (v: boolean) => void) {
  const { lang, theme, setTheme, toggleLang } = useTheme();
  const q = useQuery({ queryKey: ["admin", "preferences"], queryFn: getPreferences, retry: false, staleTime: Infinity });
  const enabled = q.isSuccess;
  const [choice, setChoice] = useState<ThemeChoice>(() => (localStorage.getItem(THEME_CHOICE_KEY) as ThemeChoice) || theme);
  const loaded = useRef(false);

  useEffect(() => {
    if (!q.isSuccess || loaded.current) return;
    loaded.current = true;
    const p = q.data;
    if (p.sidebar_collapsed !== null) setCollapsed(p.sidebar_collapsed);
    if (p.language && p.language !== lang) toggleLang();
    if (p.theme) {
      setChoice(p.theme);
      setTheme(resolveTheme(p.theme));
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q.isSuccess]);

  const save = useCallback(
    (values: Parameters<typeof savePreferences>[0]) => {
      if (enabled) savePreferences(values).catch(() => undefined);
    },
    [enabled],
  );

  const chooseTheme = useCallback(
    (next: ThemeChoice) => {
      setChoice(next);
      localStorage.setItem(THEME_CHOICE_KEY, next);
      setTheme(resolveTheme(next));
      save({ theme: next });
    },
    [save, setTheme],
  );

  return { choice, chooseTheme, save };
}

/** True while the browser is offline or a request failed before any answer came back (network error). */
export function useConnection() {
  const qc = useQueryClient();
  const [offline, setOffline] = useState(typeof navigator !== "undefined" && navigator.onLine === false);
  const [failed, setFailed] = useState(false);
  const [checking, setChecking] = useState(false);

  useEffect(() => {
    const on = () => { setOffline(false); setFailed(false); };
    const off = () => setOffline(true);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    // a request may already have failed before this hook mounted
    if (qc.getQueryCache().getAll().some((q) => q.state.status === "error" && !(q.state.error instanceof ApiError))) {
      setFailed(true);
    }
    const unsub = qc.getQueryCache().subscribe((e) => {
      if (e.type !== "updated") return;
      const a = e.action;
      if (a.type === "error" && !(a.error instanceof ApiError)) setFailed(true);
      if (a.type === "success") setFailed(false);
    });
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
      unsub();
    };
  }, [qc]);

  const retry = useCallback(async () => {
    setChecking(true);
    setOffline(typeof navigator !== "undefined" && navigator.onLine === false);
    try {
      await qc.refetchQueries({ type: "active" });
    } finally {
      setChecking(false);
    }
  }, [qc]);

  return { down: offline || failed, checking, retry };
}

export function ConnectionBanner({ isAr, checking, onRetry }: { isAr: boolean; checking: boolean; onRetry: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 border-b border-destructive/40 bg-destructive/10 px-4 py-2 text-sm">
      <WifiOff className="h-4 w-4" aria-hidden="true" />
      <span>
        {isAr
          ? "انقطع الاتصال. لن تُحفظ التغييرات حتى يعود الاتصال."
          : "Connection lost. Changes cannot be saved until it is back."}
      </span>
      <Button size="sm" variant="outline" className="ms-auto" disabled={checking} onClick={onRetry}>
        {checking ? (isAr ? "جارٍ المحاولة…" : "Retrying…") : (isAr ? "إعادة المحاولة" : "Retry")}
      </Button>
    </div>
  );
}

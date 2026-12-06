/**
 * Shared helper for the per-page RTL smoke tests: renders a page in Arabic
 * under the real ThemeProvider (dir=rtl) and waits for an Arabic heading.
 */
import type { ReactElement } from "react";
import { expect, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "@/hooks/use-theme";
import { AuthProvider } from "@/hooks/use-auth";
import { TooltipProvider } from "@/components/ui/tooltip";
import i18next from "i18next";
import { I18nextProvider, initReactI18next } from "react-i18next";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

function arabicI18n() {
  const inst = i18next.createInstance();
  inst.use(initReactI18next).init({
    lng: "ar",
    fallbackLng: "en",
    resources: { en: { translation: en }, ar: { translation: ar } },
    interpolation: { escapeValue: false },
    react: { useSuspense: false },
  });
  return inst;
}

const ARABIC = /[\u0600-\u06FF]/;

export function renderRtl(ui: ReactElement, opts: { path?: string; route?: string; fetchJson?: unknown; fetchFails?: boolean } = {}) {
  if (opts.fetchFails) {
    global.fetch = vi.fn(() => Promise.reject(new Error("network"))) as unknown as typeof fetch;
  } else if (opts.fetchJson !== undefined) {
    const body = opts.fetchJson;
    global.fetch = vi.fn(() =>
      Promise.resolve({ ok: true, status: 200, headers: new Headers({ "Content-Type": "application/json" }), json: () => Promise.resolve(body), text: () => Promise.resolve(JSON.stringify(body)) }),
    ) as unknown as typeof fetch;
  }
  const store = localStorage as unknown as { getItem: ReturnType<typeof vi.fn> };
  store.getItem.mockImplementation((k: string) => (k === "usam-lang" ? "ar" : null));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <I18nextProvider i18n={arabicI18n()}>
    <QueryClientProvider client={client}>
      <ThemeProvider><TooltipProvider>
        <AuthProvider>
          <MemoryRouter initialEntries={[opts.route ?? "/"]}>
            <Routes>
              <Route path={opts.path ?? "*"} element={ui} />
            </Routes>
          </MemoryRouter>
        </AuthProvider>
      </TooltipProvider></ThemeProvider>
    </QueryClientProvider>
    </I18nextProvider>,
  );
}

export async function expectArabicHeading() {
  await waitFor(() => {
    const headings = screen
      .getAllByRole("heading")
      .filter((h) => !h.closest("nav, aside, footer"));
    expect(headings.some((h) => ARABIC.test(h.textContent ?? ""))).toBe(true);
  });
  expect(document.documentElement.dir === "rtl" || document.body.dir === "rtl").toBe(true);
}

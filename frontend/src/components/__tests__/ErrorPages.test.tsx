import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { ComponentErrorBoundary, ErrorBoundary, PageErrorBoundary } from "@/components/ErrorBoundary";
import NotFound from "@/pages/NotFound";
import { ERROR_PAGE_TEXT, getErrorPageLang } from "@/lib/error-pages";

function Boom(): JSX.Element {
  throw new Error("kaboom");
}

let flaky = true;
function Flaky() {
  if (flaky) throw new Error("first render fails");
  return <p>recovered</p>;
}

// src/test/setup.ts replaces localStorage with vi.fn() stubs, so answer reads from a variable.
let storedLang: "en" | "ar" | null = null;
function setLang(lang: "en" | "ar" | null) {
  storedLang = lang;
  (window.localStorage.getItem as unknown as ReturnType<typeof vi.fn>).mockImplementation((k: string) =>
    k === "usam-lang" ? storedLang : null,
  );
}

beforeEach(() => {
  setLang(null);
  vi.spyOn(console, "error").mockImplementation(() => {});
  flaky = true;
});
afterEach(() => {
  vi.restoreAllMocks();
  setLang(null);
});

describe("language", () => {
  it("defaults to English and follows the stored language", () => {
    expect(getErrorPageLang()).toBe("en");
    setLang("ar");
    expect(getErrorPageLang()).toBe("ar");
  });

  it("has the same keys in English and Arabic", () => {
    expect(Object.keys(ERROR_PAGE_TEXT.ar).sort()).toEqual(Object.keys(ERROR_PAGE_TEXT.en).sort());
    for (const v of Object.values(ERROR_PAGE_TEXT.ar)) expect(v.trim().length).toBeGreaterThan(0);
  });
});

describe("404 page", () => {
  it("renders in English with a way home", () => {
    render(<MemoryRouter initialEntries={["/nope"]}><NotFound /></MemoryRouter>);
    expect(screen.getByText(ERROR_PAGE_TEXT.en.notFoundTitle)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: ERROR_PAGE_TEXT.en.goHome })).toHaveAttribute("href", "/");
  });

  it("renders in Arabic, right to left", () => {
    setLang("ar");
    const { container } = render(<MemoryRouter><NotFound /></MemoryRouter>);
    expect(screen.getByText(ERROR_PAGE_TEXT.ar.notFoundTitle)).toBeInTheDocument();
    expect(container.firstElementChild).toHaveAttribute("dir", "rtl");
  });
});

describe("error boundary page", () => {
  it("shows the English error page and recovers on Try again", () => {
    render(<ErrorBoundary><Flaky /></ErrorBoundary>);
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByText(ERROR_PAGE_TEXT.en.errorTitle)).toBeInTheDocument();
    expect(screen.queryByText("first render fails")).toBeNull(); // no raw error text for users
    flaky = false;
    fireEvent.click(screen.getByRole("button", { name: ERROR_PAGE_TEXT.en.tryAgain }));
    expect(screen.getByText("recovered")).toBeInTheDocument();
  });

  it("shows the Arabic error page, right to left", () => {
    setLang("ar");
    render(<ErrorBoundary><Boom /></ErrorBoundary>);
    expect(screen.getByText(ERROR_PAGE_TEXT.ar.errorTitle)).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveAttribute("dir", "rtl");
    expect(screen.getByRole("button", { name: ERROR_PAGE_TEXT.ar.tryAgain })).toBeInTheDocument();
  });

  it("page and component boundaries are bilingual too", () => {
    setLang("ar");
    const { unmount } = render(<PageErrorBoundary><Boom /></PageErrorBoundary>);
    expect(screen.getByText(ERROR_PAGE_TEXT.ar.pageErrorTitle)).toBeInTheDocument();
    unmount();
    render(<ComponentErrorBoundary><Boom /></ComponentErrorBoundary>);
    expect(screen.getByText(ERROR_PAGE_TEXT.ar.componentErrorTitle)).toBeInTheDocument();
  });

  it("a custom fallback still wins", () => {
    render(<ErrorBoundary fallback={<p>custom</p>}><Boom /></ErrorBoundary>);
    expect(screen.getByText("custom")).toBeInTheDocument();
  });
});

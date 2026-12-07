/** Skeleton placeholders are laid out like the content they stand in for and say "Loading" in the page language. */
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { RouteSkeleton, skeletonKindFor } from "../RouteSkeletons";
import { ProfileStrengthCard, ApplicationsSummaryCard } from "../dashboard/CandidateCards";
import { JobFitCard } from "../job-page/JobFitCard";

const mocks = vi.hoisted(() => ({ lang: "en", getMatchBreakdown: vi.fn() }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/services/recommendations", () => ({ getMatchBreakdown: mocks.getMatchBreakdown }));

describe("route skeletons", () => {
  it.each([
    ["/jobs", "list"],
    ["/app/jobs", "list"],
    ["/jobs/backend-engineer", "detail"],
    ["/app/jobs/backend-engineer", "detail"],
    ["/companies/acme", "detail"],
    ["/pricing", "spinner"],
    ["/", "spinner"],
  ])("%s gets the %s placeholder", (path, kind) => {
    expect(skeletonKindFor(path)).toBe(kind);
  });

  it.each([
    ["en", "Loading…"],
    ["ar", "جارٍ التحميل…"],
  ])("announces loading in %s through i18n", (lang, text) => {
    mocks.lang = lang;
    render(<MemoryRouter initialEntries={["/jobs/x"]}><RouteSkeleton /></MemoryRouter>);
    expect(screen.getByRole("status")).toHaveTextContent(text);
    expect(screen.getByTestId("route-skeleton-detail").querySelector(".lg\\:grid-cols-3")).not.toBeNull();
  });

  it("the jobs list placeholder has the page container and five card blocks", () => {
    mocks.lang = "en";
    render(<MemoryRouter initialEntries={["/jobs"]}><RouteSkeleton /></MemoryRouter>);
    const list = screen.getByTestId("route-skeleton-list");
    expect(list).toHaveClass("container");
    expect(list.querySelectorAll(".h-32")).toHaveLength(5);
  });
});

describe("dashboard and job fit skeletons", () => {
  it.each([["en", "Loading"], ["ar", "جارٍ التحميل"]])("profile strength and applications cards keep their shape while loading (%s)", (lang, text) => {
    const isAr = lang === "ar";
    render(
      <MemoryRouter>
        <ProfileStrengthCard isAr={isAr} loading error={false} onRetry={() => {}} />
        <ApplicationsSummaryCard isAr={isAr} apps={[]} loading error={false} onRetry={() => {}} />
      </MemoryRouter>,
    );
    expect(screen.getByTestId("strength-skeleton")).toHaveTextContent(text);
    expect(screen.getByTestId("apps-skeleton")).toHaveTextContent(text);
    expect(screen.getByTestId("apps-skeleton").querySelectorAll(".h-\\[62px\\]")).toHaveLength(3);
  });

  it("the job fit card shows a skeleton with the loading text while the breakdown loads", () => {
    mocks.getMatchBreakdown.mockReturnValue(new Promise(() => {}));
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><JobFitCard jobUuid="u-1" isAr={false} signedIn /></QueryClientProvider>);
    const sk = screen.getByTestId("job-fit-skeleton");
    expect(sk).toHaveTextContent("Checking your skills...");
    expect(sk.querySelectorAll(".animate-pulse").length).toBeGreaterThanOrEqual(6);
  });
});

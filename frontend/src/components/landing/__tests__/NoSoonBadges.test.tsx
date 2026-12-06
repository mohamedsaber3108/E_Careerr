/**
 * Owner decision (phase 00): no "Soon" / "Coming soon" badge on the landing page at go-live.
 * A pathway without a live page is not shown at all. Landing text comes from published CMS blocks when present.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const mocks = vi.hoisted(() => ({ blocks: {} as Record<string, Record<string, unknown>>, lang: "en" }));

vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));
vi.mock("@/components/motion", () => ({
  ScrollReveal: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));
vi.mock("@/services/client", () => ({
  apiRequest: vi.fn(() => Promise.resolve({ blocks: mocks.blocks })),
}));

import { AudiencePathways } from "../AudiencePathways";
import { AudienceSwitcher } from "../AudienceSwitcher";
import { resetCmsBlocksCache } from "../use-cms-blocks";

describe("landing pathways", () => {
  beforeEach(() => {
    mocks.blocks = {};
    mocks.lang = "en";
    resetCmsBlocksCache();
  });

  it("shows only pathways that have a live page, with no Soon badge", async () => {
    render(<MemoryRouter><AudiencePathways /><AudienceSwitcher /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText(/Explore all Business/)).toBeInTheDocument());
    expect(screen.queryByText(/Government/i)).toBeNull();
    expect(screen.queryByText(/Soon/i)).toBeNull();
    expect(screen.getAllByRole("tab")).toHaveLength(2);
  });

  it("keeps the built-in text when there is no CMS block", async () => {
    render(<MemoryRouter><AudiencePathways /></MemoryRouter>);
    expect(await screen.findByText("Choose your path")).toBeInTheDocument();
  });

  it("uses the published CMS block when there is one", async () => {
    mocks.blocks = { pathways: { title: "Pick your lane" } };
    render(<MemoryRouter><AudiencePathways /></MemoryRouter>);
    expect(await screen.findByText("Pick your lane")).toBeInTheDocument();
  });
});

/**
 * Owner decision (phase 00): no "Coming soon" on the landing page at go-live.
 * The Government tile is hidden unless the switch government_audience is on.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const mocks = vi.hoisted(() => ({ on: false }));

vi.mock("@/hooks/use-public-switch", () => ({
  usePublicSwitch: () => mocks.on,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: "en", dir: "ltr" }),
}));
vi.mock("@/components/motion", () => ({
  ScrollReveal: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));

import { AudiencePathways } from "../AudiencePathways";

describe("landing Government tile", () => {
  beforeEach(() => {
    mocks.on = false;
  });

  it("is hidden while the switch is off", async () => {
    render(<MemoryRouter><AudiencePathways /></MemoryRouter>);
    await waitFor(() => expect(screen.getByText(/Explore all Business/)).toBeInTheDocument());
    expect(screen.queryByText(/Governments/)).toBeNull();
    expect(screen.queryByText(/Soon/i)).toBeNull();
    expect(screen.queryByText(/Coming soon/i)).toBeNull();
  });

  it("comes back when the switch is on", async () => {
    mocks.on = true;
    render(<MemoryRouter><AudiencePathways /></MemoryRouter>);
    expect(await screen.findByText(/Governments/)).toBeInTheDocument();
  });
});

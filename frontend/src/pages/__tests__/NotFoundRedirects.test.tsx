import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

const mocks = vi.hoisted(() => ({ apiRequest: vi.fn(), on: true }));
vi.mock("@/services/client", () => ({ apiRequest: mocks.apiRequest }));
vi.mock("@/hooks/use-public-switch", () => ({ usePublicSwitch: () => mocks.on }));

import NotFound, { isSiteTarget } from "../NotFound";

const app = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/jobs" element={<div>Jobs page</div>} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </MemoryRouter>,
  );

beforeEach(() => {
  mocks.apiRequest.mockReset();
  mocks.on = true;
  vi.spyOn(console, "error").mockImplementation(() => undefined);
});

describe("NotFound redirects (P01)", () => {
  it("navigates to the target the server returns for the missed path", async () => {
    mocks.apiRequest.mockResolvedValue({ redirects: [{ source: "/old", target: "/jobs", status_code: 301 }] });
    app("/old");
    expect(await screen.findByText("Jobs page")).toBeInTheDocument();
    expect(mocks.apiRequest).toHaveBeenCalledWith("/core/redirects/", { params: { path: "/old" }, auth: false });
  });

  it("stays on the 404 page when no redirect exists", async () => {
    mocks.apiRequest.mockResolvedValue({ redirects: [] });
    app("/nothing");
    await waitFor(() => expect(mocks.apiRequest).toHaveBeenCalled());
    expect(screen.getByText("404")).toBeInTheDocument();
  });

  it("does not call the server when the switch is off", async () => {
    mocks.on = false;
    app("/old");
    expect(screen.getByText("404")).toBeInTheDocument();
    expect(mocks.apiRequest).not.toHaveBeenCalled();
  });

  it("refuses an off-site target from the server", async () => {
    mocks.apiRequest.mockResolvedValue({ redirects: [{ source: "/old", target: "//evil.example", status_code: 301 }] });
    app("/old");
    await waitFor(() => expect(mocks.apiRequest).toHaveBeenCalled());
    expect(screen.getByText("404")).toBeInTheDocument();
    expect(isSiteTarget("https://evil.example")).toBe(false);
    expect(isSiteTarget("/jobs")).toBe(true);
  });
});

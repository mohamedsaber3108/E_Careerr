/** SHC-06: a failed insights or alerts call shows an error with Retry, not the "no data yet" text. */
import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const m = vi.hoisted(() => ({ apiRequest: vi.fn() }));
vi.mock("@/services/client", () => ({ apiRequest: m.apiRequest }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));
vi.mock("@/components/shells/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));

import Page from "../SalaryInsights";

const renderPage = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <Page />
    </QueryClientProvider>,
  );

describe("SalaryInsights states", () => {
  it("shows Retry instead of the empty text when insights fail, and recovers", async () => {
    let fail = true;
    m.apiRequest.mockImplementation((path: string) => {
      if (path.includes("insights") && fail) return Promise.reject(Object.assign(new Error("x"), { status: 500 }));
      if (path.includes("insights")) return Promise.resolve([{ id: 1, title: "Raise due", description: "d", priority: "low", is_actionable: false }]);
      return Promise.resolve([]);
    });
    renderPage();
    const retry = await screen.findByRole("button", { name: /retry/i });
    expect(screen.queryByText(/No insights yet/)).toBeNull();
    fail = false;
    fireEvent.click(retry);
    expect(await screen.findByText("Raise due")).toBeInTheDocument();
  });

  it("shows no-permission for a 403 on alerts", async () => {
    m.apiRequest.mockImplementation((path: string) =>
      path.includes("alerts") ? Promise.reject(Object.assign(new Error("no"), { status: 403 })) : Promise.resolve([]),
    );
    renderPage();
    expect(await screen.findByTestId("no-permission-state")).toBeInTheDocument();
  });
});

/**
 * OD-01 (product judge, PR #11): an attempt whose coding questions wait for
 * grading shows a pending notice, never the failed state.
 */
import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));
vi.mock("@/components/shells/AppShell", () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));

const attempts = [
  { id: 1, assessment: { title: "Python basics" }, started_at: "2026-11-20T10:00:00Z",
    completed_at: "2026-11-20T10:30:00Z", score: 100, passed: false, status: "submitted" },
  { id: 2, assessment: { title: "SQL" }, started_at: "2026-11-21T10:00:00Z",
    completed_at: "2026-11-21T10:30:00Z", score: 40, passed: false, status: "graded" },
];

vi.mock("@/services/client", () => ({
  apiRequest: vi.fn((path: string) =>
    Promise.resolve(path.includes("attempts") ? attempts : []),
  ),
}));

import AssessmentsPage from "../Assessments";

describe("Assessments attempts tab", () => {
  it("shows a pending notice for submitted attempts and keeps the fail state for graded ones", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <AssessmentsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: /My Attempts/ }));
    await waitFor(() => expect(screen.getByText("Python basics")).toBeTruthy());
    const notice = screen.getByRole("status");
    expect(notice.textContent).toContain("waiting for grading");
    expect(notice.textContent).toContain("not a fail");
    // The pending attempt shows no percent; the graded one still does.
    expect(screen.queryByText("100%")).toBeNull();
    expect(screen.getByText("40%")).toBeTruthy();
  });
});

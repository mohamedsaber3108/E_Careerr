/** Audiences never mix: candidates are sent away from employer pages and employers from candidate-only pages. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { RequireCandidate, RequireEmployer } from "../RequireRole";

const mocks = vi.hoisted(() => ({ role: "user", lang: "en", toast: vi.fn() }));
vi.mock("sonner", () => ({ toast: mocks.toast }));
vi.mock("@/hooks/use-auth", () => ({
  useAuth: () => ({ isAuthenticated: true, isLoading: false, user: { role: mocks.role } }),
}));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }) }));

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/app/employer/dashboard" element={<RequireEmployer><p>employer page</p></RequireEmployer>} />
        <Route path="/app/resume" element={<RequireCandidate><p>cv builder</p></RequireCandidate>} />
        <Route path="/app/dashboard" element={<RequireCandidate><p>candidate dashboard with daily picks</p></RequireCandidate>} />
        <Route path="*" element={<Where />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("audience guards", () => {
  beforeEach(() => {
    mocks.toast.mockReset();
    mocks.lang = "en";
  });

  it("sends a candidate away from employer pages to the candidate home, with a message", async () => {
    mocks.role = "user";
    renderAt("/app/employer/dashboard");
    expect(screen.queryByText("employer page")).toBeNull();
    expect(screen.getByText("candidate dashboard with daily picks")).toBeInTheDocument();
    await waitFor(() => expect(mocks.toast).toHaveBeenCalledWith("That page is for employer accounts. We took you to your dashboard.", { id: "wrong-role" }));
  });

  it("sends an employer away from the CV builder and the candidate dashboard", async () => {
    mocks.role = "employer";
    renderAt("/app/resume");
    expect(screen.queryByText("cv builder")).toBeNull();
    expect(screen.getByText("employer page")).toBeInTheDocument();
    await waitFor(() => expect(mocks.toast).toHaveBeenCalledWith("That page is for job seekers. We took you to your employer dashboard.", { id: "wrong-role" }));
  });

  it("keeps each audience on its own pages", async () => {
    mocks.role = "jobseeker";
    const a = renderAt("/app/resume");
    expect(screen.getByText("cv builder")).toBeInTheDocument();
    a.unmount();
    mocks.role = "employer";
    renderAt("/app/employer/dashboard");
    expect(screen.getByText("employer page")).toBeInTheDocument();
    expect(mocks.toast).not.toHaveBeenCalled();
  });

  it("explains in Arabic", async () => {
    mocks.role = "employer";
    mocks.lang = "ar";
    renderAt("/app/dashboard");
    await waitFor(() => expect(mocks.toast).toHaveBeenCalledWith("هذه الصفحة للباحثين عن عمل. نقلناك إلى لوحة صاحب العمل.", { id: "wrong-role" }));
  });
});

/** Spec 11 R5: the onboarding wizard tells the struggle watcher which form step is on screen. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import OnboardingWizard from "../OnboardingWizard";

const mocks = vi.hoisted(() => ({
  getState: vi.fn(),
  saveGoals: vi.fn(),
  markStep: vi.fn(),
  getReport: vi.fn(),
  watch: vi.fn(),
}));

vi.mock("@/services/onboardingWizard", () => ({
  onboardingWizard: {
    getState: mocks.getState,
    saveGoals: mocks.saveGoals,
    markStep: mocks.markStep,
    getReport: mocks.getReport,
  },
}));
vi.mock("@/services/profile", () => ({ profileApi: { uploadCV: vi.fn() } }));
vi.mock("@/lib/track", () => ({ track: vi.fn() }));
vi.mock("@/lib/struggle", () => ({ useStruggleWatch: (step: string | null) => mocks.watch(step) }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));
vi.mock("@/components/shells/AppShell", () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));

const STATE = {
  steps_completed: [],
  cv: { parse_status: "done", has_cv: true, parsed_at: null },
  skills: ["Python"],
  goals: { role: "", country: "", salary_min: null, open_to_remote: true, portfolio_url: "" },
};
const REPORT = {
  completeness: { score: 50, breakdown: {} },
  strengths: [],
  gaps: { profile_fields: [], skills: [] },
  jobs: [],
  goals: STATE.goals,
};

const lastStep = () => mocks.watch.mock.calls[mocks.watch.mock.calls.length - 1][0];

describe("OnboardingWizard and the struggle watcher", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.getState.mockResolvedValue(STATE);
    mocks.markStep.mockResolvedValue({});
    mocks.saveGoals.mockResolvedValue({});
    mocks.getReport.mockResolvedValue(REPORT);
  });

  it("watches each form step by name and nothing on the report", async () => {
    render(
      <MemoryRouter>
        <OnboardingWizard />
      </MemoryRouter>,
    );
    expect(lastStep()).toBe("onboarding/cv_upload");
    fireEvent.click(await screen.findByRole("button", { name: "Next" }));
    await screen.findByText("Python");
    expect(lastStep()).toBe("onboarding/skills");
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await screen.findByLabelText("Target role");
    expect(lastStep()).toBe("onboarding/goals");
    fireEvent.change(screen.getByLabelText("Target role"), { target: { value: "QA" } });
    fireEvent.click(screen.getByRole("button", { name: "See my report" }));
    await waitFor(() => expect(mocks.getReport).toHaveBeenCalled());
    await waitFor(() => expect(lastStep()).toBeNull()); // a result to read is not a form step
  });
});

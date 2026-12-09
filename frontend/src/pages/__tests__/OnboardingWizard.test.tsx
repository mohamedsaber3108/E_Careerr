/**
 * Spec 08 task 1: onboarding wizard. Steps, direct-apply-only report,
 * onboarding_step_completed events, flag-off state, and Arabic/RTL render.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import OnboardingWizard from "../OnboardingWizard";
import axe from "axe-core";
import { ApiError } from "@/services/client";

const mocks = vi.hoisted(() => ({
  getState: vi.fn(),
  saveGoals: vi.fn(),
  markStep: vi.fn(),
  getReport: vi.fn(),
  uploadCV: vi.fn(),
  track: vi.fn(),
  lang: "en",
}));

vi.mock("@/services/onboardingWizard", () => ({
  onboardingWizard: {
    getState: mocks.getState,
    saveGoals: mocks.saveGoals,
    markStep: mocks.markStep,
    getReport: mocks.getReport,
  },
}));
vi.mock("@/services/profile", () => ({ profileApi: { uploadCV: mocks.uploadCV } }));
vi.mock("@/lib/track", () => ({ track: mocks.track }));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));
vi.mock("@/components/shells/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));

const STATE = {
  steps_completed: [],
  cv: { parse_status: "done", has_cv: true, parsed_at: null },
  skills: ["Python", "SQL"],
  goals: { role: "", country: "", salary_min: null, open_to_remote: true, portfolio_url: "" },
};

const REPORT = {
  completeness: { score: 62.5, breakdown: {} },
  strengths: [{ kind: "skills", label: "Python, SQL" }],
  gaps: { profile_fields: ["Headline"], skills: ["Docker"] },
  jobs: [
    {
      job_id: "j1", job_title: "Data Analyst", company_name: "Acme", location: "Cairo",
      score: 0.8, match_reasons: ["skills"], apply_url: "https://acme.example/jobs/1",
    },
  ],
  goals: STATE.goals,
};

function renderPage() {
  return render(
    <MemoryRouter>
      <OnboardingWizard />
    </MemoryRouter>,
  );
}

describe("OnboardingWizard goal hand-off (FE-20)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    sessionStorage.clear();
    mocks.lang = "en";
    mocks.getState.mockResolvedValue(STATE);
  });

  it("links to the page of an allowlisted goal", async () => {
    render(
      <MemoryRouter initialEntries={["/app/onboarding?goal=interview"]}>
        <OnboardingWizard />
      </MemoryRouter>,
    );
    const link = await screen.findByRole("link", { name: "Continue to interview practice" });
    expect(link.getAttribute("href")).toBe("/app/interviews");
  });

  it("shows the Arabic label when the language is Arabic", async () => {
    mocks.lang = "ar";
    render(
      <MemoryRouter initialEntries={["/app/onboarding?goal=alerts"]}>
        <OnboardingWizard />
      </MemoryRouter>,
    );
    const link = await screen.findByRole("link", { name: /تنبيهات الوظائف/ });
    expect(link.getAttribute("href")).toBe("/app/alerts");
  });

  it("ignores an unknown or malicious goal", async () => {
    render(
      <MemoryRouter initialEntries={["/app/onboarding?goal=https://evil.example/x"]}>
        <OnboardingWizard />
      </MemoryRouter>,
    );
    await screen.findByRole("button", { name: "Next" });
    expect(screen.queryByText(/Continue to/)).toBeNull();
    expect(document.querySelector('a[href*="evil"]')).toBeNull();
  });
});

async function toGoals() {
  fireEvent.click(await screen.findByRole("button", { name: "Next" }));
  await screen.findByText("Python");
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  await screen.findByLabelText("Target role");
}

describe("OnboardingWizard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.lang = "en";
    mocks.getState.mockResolvedValue(STATE);
    mocks.markStep.mockResolvedValue({});
    mocks.saveGoals.mockResolvedValue({});
    mocks.getReport.mockResolvedValue(REPORT);
  });

  it("shows the unavailable message when the server flag is off", async () => {
    mocks.getState.mockRejectedValue(new ApiError("off", 403));
    renderPage();
    expect(await screen.findByText("The setup wizard is not available right now.")).toBeTruthy();
  });

  it("shows parsed skills and emits onboarding_step_completed per step", async () => {
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Next" }));
    expect(await screen.findByText("Python")).toBeTruthy();
    expect(mocks.track).toHaveBeenCalledWith("onboarding_step_completed", { step: "cv_upload", total_steps: 4 });
  });

  it("requires a role and rejects a non-http portfolio link", async () => {
    renderPage();
    await toGoals();
    fireEvent.click(await screen.findByRole("button", { name: "See my report" }));
    expect(await screen.findByText("Enter a target role.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Target role"), { target: { value: "QA" } });
    fireEvent.change(screen.getByLabelText("Portfolio link (optional)"), { target: { value: "javascript:alert(1)" } });
    fireEvent.click(screen.getByRole("button", { name: "See my report" }));
    expect(await screen.findByText("Enter a link that starts with http:// or https://")).toBeTruthy();
    expect(mocks.saveGoals).not.toHaveBeenCalled();
  });

  it("saves goals, loads the report and lists direct-apply jobs only from the server", async () => {
    renderPage();
    await toGoals();
    fireEvent.change(await screen.findByLabelText("Target role"), { target: { value: "Data Analyst" } });
    fireEvent.click(screen.getByRole("button", { name: "See my report" }));
    await waitFor(() => expect(mocks.saveGoals).toHaveBeenCalled());
    expect(mocks.saveGoals.mock.calls[0][0]).toMatchObject({ role: "Data Analyst", salary_min: null });
    expect(await screen.findByText("Data Analyst")).toBeTruthy();
    const apply = screen.getByRole("link", { name: "Apply on employer site" });
    expect(apply.getAttribute("href")).toBe("https://acme.example/jobs/1");
    expect(apply.getAttribute("rel")).toContain("noopener");
    expect(screen.getByText(/62.5%/)).toBeTruthy();
    await waitFor(() =>
      expect(mocks.track).toHaveBeenCalledWith("onboarding_step_completed", { step: "report", total_steps: 4 }),
    );
  });

  it("shows an honest empty state when no verified jobs exist", async () => {
    mocks.getReport.mockResolvedValue({ ...REPORT, jobs: [] });
    renderPage();
    await toGoals();
    fireEvent.change(await screen.findByLabelText("Target role"), { target: { value: "QA" } });
    fireEvent.click(screen.getByRole("button", { name: "See my report" }));
    expect(await screen.findByText(/No verified direct-apply jobs/)).toBeTruthy();
  });

  it("renders Arabic strings", async () => {
    mocks.lang = "ar";
    renderPage();
    expect(await screen.findByText("جهّز ملفك المهني")).toBeTruthy();
  });

  it("shows a loading line, then a retryable error when the state fails to load", async () => {
    mocks.getState.mockRejectedValueOnce(new ApiError("down", 500));
    renderPage();
    expect(screen.getByRole("status")).toHaveTextContent("Loading your setup...");
    expect(await screen.findByText("Could not load your setup. Try again.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("button", { name: "Next" })).toBeTruthy();
  });

  it.each(["en", "ar"])("has no axe violations on the first step and the goals step (%s)", async (lang) => {
    mocks.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    const { container } = renderPage();
    await waitFor(() => expect(container.querySelector("input[type=file]")).toBeTruthy());
    const rules = { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } };
    expect((await axe.run(container, rules)).violations.map((v) => v.id)).toEqual([]);
    const buttons = container.querySelectorAll("button");
    fireEvent.click(buttons[buttons.length - 1]);
    await screen.findByText(/Python/);
    fireEvent.click(container.querySelectorAll("button")[container.querySelectorAll("button").length - 1]);
    await waitFor(() => expect(container.querySelector("#wizard-role")).toBeTruthy());
    expect((await axe.run(container, rules)).violations.map((v) => v.id)).toEqual([]);
  });
});

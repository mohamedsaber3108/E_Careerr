/** FT-25 step 2: the practice pages show only while the `education_practice_visible` switch is on. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { ThemeProvider } from "@/hooks/use-theme";

const loadFeatureMaturity = vi.fn();
vi.mock("@/hooks/use-feature-maturity", () => ({ loadFeatureMaturity: () => loadFeatureMaturity() }));

import { PracticeGate } from "../PracticeGate";
import { isPracticePath, withoutPractice } from "@/hooks/use-practice-visible";

function view(path = "/app/assessments") {
  return render(
    <ThemeProvider>
      <MemoryRouter initialEntries={[path]}>
        <PracticeGate>
          <p>practice page body</p>
        </PracticeGate>
      </MemoryRouter>
    </ThemeProvider>,
  );
}

beforeEach(() => {
  loadFeatureMaturity.mockReset();
});

describe("isPracticePath", () => {
  it("matches the three practice pages, with query, hash, trailing slash and sub paths", () => {
    for (const p of ["/app/interviews", "/app/coding-practice", "/app/assessments", "/app/interviews/", "/app/interviews?x=1", "/app/assessments#a", "/app/interviews/42"]) {
      expect(isPracticePath(p)).toBe(true);
    }
  });
  it("does not match other pages", () => {
    for (const p of ["/app/jobs", "/app/resume", "/app/interviews-extra", "/interviews", "", undefined, null]) {
      expect(isPracticePath(p as string | undefined | null)).toBe(false);
    }
  });
});

describe("withoutPractice", () => {
  const items = [{ to: "/app/jobs" }, { to: "/app/interviews" }, { to: "/app/assessments" }, { to: "/app/rashid" }];
  it("drops the practice links while the switch is off or still loading", () => {
    expect(withoutPractice(items, false).map((i) => i.to)).toEqual(["/app/jobs", "/app/rashid"]);
    expect(withoutPractice(items, null).map((i) => i.to)).toEqual(["/app/jobs", "/app/rashid"]);
  });
  it("keeps every link when the switch is on", () => {
    expect(withoutPractice(items, true)).toHaveLength(4);
  });
});

describe("PracticeGate", () => {
  it("shows the page when the switch is on", async () => {
    loadFeatureMaturity.mockResolvedValue({ education_practice_visible: "live" });
    view();
    await waitFor(() => expect(screen.getByText("practice page body")).toBeTruthy());
    expect(screen.queryByTestId("practice-hidden")).toBeNull();
  });

  it("the interview switch shows the interview page and keeps the others hidden", async () => {
    loadFeatureMaturity.mockResolvedValue({ interview_practice_visible: "live" });
    const first = view("/app/interviews");
    await waitFor(() => expect(screen.getByText("practice page body")).toBeTruthy());
    first.unmount();
    view("/app/coding-practice");
    await waitFor(() => expect(screen.getByTestId("practice-hidden")).toBeTruthy());
    expect(withoutPractice([{ to: "/app/interviews" }, { to: "/app/assessments" }], "interviews")).toEqual([{ to: "/app/interviews" }]);
  });

  it("shows a notice and not the page when the switch is off", async () => {
    loadFeatureMaturity.mockResolvedValue({});
    view();
    await waitFor(() => expect(screen.getByTestId("practice-hidden")).toBeTruthy());
    expect(screen.queryByText("practice page body")).toBeNull();
  });

  it("hides the page when the call fails (it answers an empty map)", async () => {
    loadFeatureMaturity.mockResolvedValue({});
    view();
    await waitFor(() => expect(screen.getByTestId("practice-hidden")).toBeTruthy());
  });

  it("never shows the page while the answer is still loading", () => {
    loadFeatureMaturity.mockReturnValue(new Promise(() => {}));
    view();
    expect(screen.queryByText("practice page body")).toBeNull();
    expect(screen.queryByTestId("practice-hidden")).toBeNull();
  });
});

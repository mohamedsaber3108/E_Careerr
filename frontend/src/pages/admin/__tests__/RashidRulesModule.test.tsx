/** Spec 05 task 3: rules editor saves only with a reason and valid JSON, and the test box shows applied rules. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  getRashidRules: vi.fn(),
  createRashidRule: vi.fn(),
  updateRashidRule: vi.fn(),
  testRashidRules: vi.fn(),
  lang: "en" as "en" | "ar",
}));

vi.mock("@/services/rashidAdmin", () => ({ ...mocks }));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import RashidRulesModule from "../modules/RashidRulesModule";
import { MODULES } from "../moduleRegistry";

const rule = { id: 3, name: "No CV", instruction: "Guide to the builder", condition: {}, priority: 5, audience: "all",
  language: "any", is_active: true, updated_at: "2026-12-05T10:00:00Z" };
const wrap = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RashidRulesModule />
    </QueryClientProvider>,
  );

describe("RashidRulesModule", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => typeof m === "function" && "mockReset" in m && (m as any).mockReset());
    mocks.lang = "en";
    mocks.getRashidRules.mockResolvedValue({ rules: [rule], fields: ["user.has_cv"], audiences: ["all"], languages: ["any"] });
  });

  it("needs the ai.manage permission", () => {
    expect(MODULES.find((m) => m.id === "rashid-rules")?.permission).toBe("ai.manage");
  });

  it("rejects bad JSON before asking for a reason", async () => {
    wrap();
    await screen.findByText("No CV");
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("Condition (JSON)"), { target: { value: "{oops" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("The condition is not valid JSON.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Confirm" })).toBeNull();
  });

  it("saves an edit with the reason", async () => {
    mocks.updateRashidRule.mockResolvedValue(rule);
    wrap();
    await screen.findByText("No CV");
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "tune wording" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(mocks.updateRashidRule).toHaveBeenCalledWith(3, expect.objectContaining({ name: "No CV", condition: {} }), "tune wording"));
  });

  it("shows which rules the test message triggers", async () => {
    mocks.testRashidRules.mockResolvedValue({ applied: [rule], prompt_block: "PLATFORM RULES\n1. Guide", state: {} });
    wrap();
    await screen.findByText("No CV");
    fireEvent.change(screen.getByLabelText("Test message"), { target: { value: "help" } });
    fireEvent.click(screen.getByRole("button", { name: "Run test" }));
    expect(await screen.findByText(/Rules that apply: No CV/)).toBeTruthy();
    expect(mocks.testRashidRules).toHaveBeenCalledWith({ message: "help", role: "jobseeker", state: { user: { has_cv: false } } });
  });
});

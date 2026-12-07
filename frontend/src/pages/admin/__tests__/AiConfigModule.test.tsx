/**
 * Spec 01b task 4: the key box is a password field, starts empty, never shows a stored key,
 * a failed test offers "Save anyway", and switching the gateway needs a reason.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/services/client";

const mocks = vi.hoisted(() => ({
  getAiConfig: vi.fn(),
  getAiUsage: vi.fn(),
  createAiCredential: vi.fn(),
  updateAiCredential: vi.fn(),
  setAiEnabled: vi.fn(),
  testAiCredential: vi.fn(),
  testAiRoutes: vi.fn(),
  deleteAiCredential: vi.fn(),
  deleteAiRoute: vi.fn(),
  saveAiRoute: vi.fn(),
  saveAiBudget: vi.fn(),
  deleteAiBudget: vi.fn(),
  lang: "en" as "en" | "ar",
}));

vi.mock("@/services/adminPlane", () => ({ ...mocks }));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import AiConfigModule from "../modules/AiConfigModule";

const cfg = (over: Record<string, unknown> = {}) => ({
  tasks: [{ key: "chat", label: "Chat" }, { key: "fast", label: "Fast" }],
  providers: [{ key: "openai_compat", label: "OpenAI-compatible" }, { key: "bedrock", label: "AWS Bedrock" }],
  key_source: { gateway_enabled: false, legacy_source: "server_bedrock", legacy_credentials: "iam" },
  credentials: [
    { id: 1, provider: "openai_compat", label: "Main", base_url: "https://x.test/v1", has_key: true, key_last4: "wxyz",
      is_active: true, rotated_at: "2026-12-05T10:00:00Z", rotation_history: [] },
  ],
  routes: [],
  budgets: [],
  ...over,
});

const wrap = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AiConfigModule />
    </QueryClientProvider>,
  );

describe("AiConfigModule", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => typeof m === "function" && "mockReset" in m && (m as any).mockReset());
    mocks.lang = "en";
    mocks.getAiConfig.mockResolvedValue(cfg());
    mocks.getAiUsage.mockResolvedValue({ days: 30, month_spend_usd: "1.50", by_feature: [], by_day: [], by_user: [], status: [] });
  });

  it("shows the key as the last 4 characters only and never as text", async () => {
    wrap();
    expect(await screen.findByText("…wxyz")).toBeInTheDocument();
    expect(screen.getByText(/server_bedrock/)).toBeInTheDocument();
    expect(document.body.innerHTML).not.toMatch(/sk-/);
  });

  it("shows the AI credits panel with the charging state", async () => {
    mocks.getAiUsage.mockResolvedValue({ days: 30, month_spend_usd: "0", by_feature: [], by_day: [], by_user: [], status: [],
      credits: { enforced: false, configured: true, total_used: 7, top: [{ subject_type: "user", subject_id: "5", used: 7 }] } });
    wrap();
    const panel = await screen.findByTestId("ai-credits-panel");
    expect(panel).toHaveTextContent("Charging is off");
    expect(panel).toHaveTextContent("Used this period: 7");
    expect(panel).toHaveTextContent("user #5");
  });

  it("the replace-key field is a password input and starts empty", async () => {
    wrap();
    await screen.findByText("…wxyz");
    fireEvent.click(screen.getByRole("button", { name: "Replace key" }));
    const field = await screen.findByLabelText("API key");
    expect(field).toHaveAttribute("type", "password");
    expect(field).toHaveValue("");
  });

  it("a failed test shows the result and Save anyway resubmits with the confirmation", async () => {
    const failed = { ok: false, latency_ms: 120, model: "m1", provider: "openai_compat", error: "Provider answered 401" };
    mocks.createAiCredential
      .mockRejectedValueOnce(new ApiError("test failed", 422, { errors: { code: "test_failed", test: failed } }))
      .mockResolvedValueOnce({ id: 2 });
    wrap();
    await screen.findByText("…wxyz");
    fireEvent.click(screen.getByRole("button", { name: "Add a provider", exact: false } as any));
    fireEvent.change(await screen.findByLabelText("Label"), { target: { value: "Backup" } });
    fireEvent.change(screen.getByLabelText("API key"), { target: { value: "sk-secret-value-123456" } });
    fireEvent.change(screen.getByLabelText("Model for the test"), { target: { value: "m1" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "new vendor" } });
    fireEvent.click(screen.getByRole("button", { name: "Test and save" }));
    expect(await screen.findByText(/Connection failed/)).toBeInTheDocument();
    expect(screen.getByText(/Provider answered 401/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Save anyway" }));
    await waitFor(() => expect(mocks.createAiCredential).toHaveBeenCalledTimes(2));
    expect(mocks.createAiCredential.mock.calls[0][0].save_anyway).toBe(false);
    expect(mocks.createAiCredential.mock.calls[1][0].save_anyway).toBe(true);
    expect(mocks.createAiCredential.mock.calls[1][0].provider).toBe("openai_compat");
  });

  it("testing a saved key shows provider, model, latency and result, and never a key", async () => {
    mocks.testAiCredential.mockResolvedValue({ ok: true, latency_ms: 87, model: "m1", provider: "openai_compat", error: "" });
    wrap();
    await screen.findByText("…wxyz");
    fireEvent.change(screen.getByLabelText("Main test model"), { target: { value: "m1" } });
    fireEvent.click(screen.getByRole("button", { name: "Test connection" }));
    const status = await screen.findByText(/Connection works/);
    expect(status).toHaveTextContent("openai_compat · m1 · 87 ms");
    expect(mocks.testAiCredential).toHaveBeenCalledWith({ credential_id: 1, model_id: "m1" });
    expect(document.body.innerHTML).not.toMatch(/sk-/);
  });

  it("a saved new key is cleared from the form and never shown", async () => {
    mocks.createAiCredential.mockResolvedValue({ id: 2 });
    wrap();
    await screen.findByText("…wxyz");
    fireEvent.click(screen.getByRole("button", { name: "Add a provider", exact: false } as any));
    fireEvent.change(await screen.findByLabelText("Label"), { target: { value: "Backup" } });
    fireEvent.change(screen.getByLabelText("API key"), { target: { value: "sk-typed-secret-987654" } });
    fireEvent.change(screen.getByLabelText("Model for the test"), { target: { value: "m1" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "new vendor" } });
    fireEvent.click(screen.getByRole("button", { name: "Test and save" }));
    await waitFor(() => expect(mocks.createAiCredential).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.queryByLabelText("API key")).toBeNull());  // form closed after save
    expect(document.body.innerHTML).not.toMatch(/sk-typed-secret/);
  });

  it("shows and saves an optional daily budget limit", async () => {
    mocks.getAiConfig.mockResolvedValue(cfg({ budgets: [
      { id: 4, scope: "global", feature_key: "", monthly_limit_usd: "100.00", hard_stop: true, spent_usd: "3",
        remaining_usd: "97", daily_limit_usd: "5.00", spent_today_usd: "1.20" },
    ] }));
    mocks.saveAiBudget.mockResolvedValue({});
    wrap();
    expect(await screen.findByTestId("budget-daily-4")).toHaveTextContent("daily $5.00 (today $1.20)");
    fireEvent.change(screen.getByLabelText("monthly limit"), { target: { value: "200" } });
    fireEvent.change(screen.getByLabelText("daily limit"), { target: { value: "8" } });
    fireEvent.click(screen.getByRole("button", { name: "Save budget" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "raise cap" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(mocks.saveAiBudget).toHaveBeenCalledWith(expect.objectContaining({
      scope: "global", monthly_limit_usd: "200", daily_limit_usd: "8", reason: "raise cap" })));
  });

  it("turning the gateway on needs a reason", async () => {
    mocks.setAiEnabled.mockResolvedValue({ enabled: true });
    wrap();
    await screen.findByText("…wxyz");
    fireEvent.click(screen.getByRole("switch", { name: "gateway switch" }));
    const reason = await screen.findByLabelText("Reason");
    const confirm = screen.getByRole("button", { name: "Confirm" });
    expect(confirm).toBeDisabled();
    fireEvent.change(reason, { target: { value: "go live" } });
    fireEvent.click(confirm);
    await waitFor(() => expect(mocks.setAiEnabled).toHaveBeenCalledWith(true, "go live"));
  });

  it("tests every task route and shows latency and result per task", async () => {
    mocks.getAiConfig.mockResolvedValue(cfg({
      routes: [{ id: 5, task: "chat", credential_id: 1, model_id: "m1", is_active: true, fallback_route_id: null }],
    }));
    mocks.testAiRoutes.mockResolvedValue({ results: [
      { route_id: 5, task: "chat", provider: "openai_compat", model: "m1", fallback: "m2", ok: true, latency_ms: 120, error: "" },
      { route_id: 6, task: "fast", provider: "openai_compat", model: "m3", fallback: "", ok: false, latency_ms: 40, error: "Provider answered 401" },
      { route_id: 7, task: "chat", provider: "openai_compat", model: "v", fallback: "", ok: null, latency_ms: 0, error: "" },
    ] });
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: "Test every task route" }));
    const box = await screen.findByTestId("route-tests");
    await waitFor(() => expect(box).toHaveTextContent("120 ms"));
    expect(box).toHaveTextContent("works");
    expect(box).toHaveTextContent("Provider answered 401");
    expect(box).toHaveTextContent("not testable here");
    expect(document.body.innerHTML).not.toMatch(/sk-/);
  });

  it("shows cost and calls per product area and per task route for 1, 7 and 30 days", async () => {
    mocks.getAiUsage.mockImplementation(async (days: number) => ({
      days, month_spend_usd: "1", by_feature: [], by_day: [], by_user: [], status: [],
      by_area: [
        { area: "rashid", calls: days * 2, cost_usd: "0.15", errors: 0 },
        { area: "cover_letters", calls: 1, cost_usd: "0.03", errors: 1 },
        { area: "admin_agent", calls: 1, cost_usd: "0.04", errors: 0 },
      ],
      by_task: [{ task: "chat", calls: 3, cost_usd: "0.18", errors: 1 }],
      by_staff: [{ staff_id: 9, calls: 1, cost_usd: "0.04" }],
    }));
    wrap();
    const area = await screen.findByTestId("usage-by-area");
    await waitFor(() => expect(area).toHaveTextContent("Rashid14$0.1500"));
    expect(area).toHaveTextContent("Cover letters");
    expect(area).toHaveTextContent("Admin agent");
    expect(screen.getByTestId("usage-by-task")).toHaveTextContent("Chat3$0.1800");
    expect(screen.getByTestId("ai-usage-breakdown")).toHaveTextContent("#9 1 · $0.0400");
    fireEvent.click(screen.getByRole("button", { name: "30 days" }));
    await waitFor(() => expect(screen.getByTestId("usage-by-area")).toHaveTextContent("Rashid60"));
    fireEvent.click(screen.getByRole("button", { name: "1 day" }));
    await waitFor(() => expect(screen.getByTestId("usage-by-area")).toHaveTextContent("Rashid2$"));
    expect(mocks.getAiUsage).toHaveBeenCalledWith(1);
    expect(mocks.getAiUsage).toHaveBeenCalledWith(7);
    expect(mocks.getAiUsage).toHaveBeenCalledWith(30);
  });

  it("shows the usage areas in Arabic", async () => {
    mocks.lang = "ar";
    mocks.getAiUsage.mockResolvedValue({ days: 7, month_spend_usd: "0", by_feature: [], by_day: [], by_user: [], status: [],
      by_area: [{ area: "cv_tailor", calls: 2, cost_usd: "0.2", errors: 0 }], by_task: [] });
    wrap();
    expect(await screen.findByText("تحسين السيرة الذاتية")).toBeInTheDocument();
    expect(screen.getByText("الاستخدام والتكلفة")).toBeInTheDocument();
  });

  it("shows permission denied for a 403", async () => {
    mocks.getAiConfig.mockRejectedValue(new ApiError("no", 403, {}));
    wrap();
    expect(await screen.findByText("You do not have permission for this page.")).toBeInTheDocument();
  });

  it("renders in Arabic", async () => {
    mocks.lang = "ar";
    wrap();
    expect(await screen.findByText("موديل الذكاء الاصطناعي ومفتاح الـAPI")).toBeInTheDocument();
  });
});

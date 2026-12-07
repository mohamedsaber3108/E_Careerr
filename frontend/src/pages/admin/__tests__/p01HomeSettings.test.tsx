import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import fs from "node:fs";
import path from "node:path";

const mocks = vi.hoisted(() => ({
  getHomeTiles: vi.fn(),
  getAdminMe: vi.fn(),
  apiRequest: vi.fn(),
  lang: "en" as "en" | "ar",
}));
vi.mock("@/services/adminHome", () => ({ getHomeTiles: mocks.getHomeTiles }));
vi.mock("@/services/adminPlane", () => ({ getAdminMe: mocks.getAdminMe }));
vi.mock("@/services/client", () => ({ ApiError: class ApiError extends Error {}, apiRequest: mocks.apiRequest }));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import { HomeTilesGrid } from "../modules/HomeTiles";
import SettingsHubModule from "../modules/SettingsHubModule";
import LegacyRashidModule from "../modules/LegacyRashidModule";
import LegacyNotificationCenterModule from "../modules/LegacyNotificationCenterModule";
import { MODULES } from "../moduleRegistry";

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);

beforeEach(() => {
  Object.values(mocks).forEach((m) => typeof m === "function" && (m as ReturnType<typeof vi.fn>).mockReset());
  mocks.lang = "en";
});

describe("home tiles", () => {
  it("draws only the tiles the server sent, each linking to its module", async () => {
    mocks.getHomeTiles.mockResolvedValue({
      generated_at: "x",
      tiles: {
        users: { total: 1200, new_7d: 30, module: "users" },
        payments: { enabled: false, module: "pricing" },
        jobs: { active: 50, verified_direct: 10, verified_pct: 20, module: "jobs" },
      },
    });
    wrap(<HomeTilesGrid />);
    expect(await screen.findByText("Payments off")).toBeInTheDocument();
    expect(screen.getByText("30 new in 7 days")).toBeInTheDocument();
    expect(screen.getByText("20% with a verified direct link")).toBeInTheDocument();
    expect(screen.queryByText("Open alerts")).toBeNull();
    expect(screen.getByText("Users").closest("a")).toHaveAttribute("href", "/admin/console/users");
  });

  it("is in Arabic", async () => {
    mocks.lang = "ar";
    mocks.getHomeTiles.mockResolvedValue({ generated_at: "x", tiles: { approvals: { pending: 4, module: "approvals" }, payments: { enabled: true, module: "pricing" } } });
    wrap(<HomeTilesGrid />);
    expect(await screen.findByText("موافقات معلّقة")).toBeInTheDocument();
    expect(screen.getByText("المدفوعات مفعّلة")).toBeInTheDocument();
  });

  it("shows nothing when the call fails or no tile is allowed", async () => {
    mocks.getHomeTiles.mockRejectedValue(new Error("off"));
    const { container } = wrap(<HomeTilesGrid />);
    await waitFor(() => expect(mocks.getHomeTiles).toHaveBeenCalled());
    expect(container.textContent).toBe("");
  });

  it("shows a per-tile error without blanking the others", async () => {
    mocks.getHomeTiles.mockResolvedValue({ generated_at: "x", tiles: { users: { error: true, module: "users" }, approvals: { pending: 1, module: "approvals" } } });
    wrap(<HomeTilesGrid />);
    expect(await screen.findByText("Could not load")).toBeInTheDocument();
    expect(screen.getByText("Pending approvals")).toBeInTheDocument();
  });
});

describe("settings hub", () => {
  it("links only to what the staff member may open", async () => {
    mocks.getAdminMe.mockResolvedValue({ permissions: ["system.flags", "jobs.import"], flags: {} });
    wrap(<SettingsHubModule />);
    expect(await screen.findByText("Feature switches")).toBeInTheDocument();
    expect(screen.getByText("CSV import")).toBeInTheDocument();
    expect(screen.queryByText("Media library")).toBeNull();
    expect(screen.getByText("CSV import").closest("a")).toHaveAttribute("href", "/admin/console/csv-import");
  });

  it("is in Arabic", async () => {
    mocks.lang = "ar";
    mocks.getAdminMe.mockResolvedValue({ permissions: ["content.review"], flags: {} });
    wrap(<SettingsHubModule />);
    expect(await screen.findByText("مكتبة الوسائط")).toBeInTheDocument();
  });
});

describe("moved Rashid usage and user notifications", () => {
  it("shows Rashid numbers and AI costs", async () => {
    mocks.apiRequest.mockImplementation(async (url: string) =>
      url.includes("rashid") ? { total_conversations: 12, today_ai_costs: { cost: 1.5, calls: 4 }, by_mode: { chat: 12 } }
        : { feature_costs: { rashid_chat: 0.25 } });
    wrap(<LegacyRashidModule />);
    expect((await screen.findAllByText("12")).length).toBeGreaterThan(0);
    expect(screen.getByText("$1.50")).toBeInTheDocument();
    expect(screen.getByText("$0.2500")).toBeInTheDocument();
  });

  it("sends a broadcast only for staff who hold notifications.manage", async () => {
    mocks.getAdminMe.mockResolvedValue({ permissions: ["reports.view", "notifications.manage"], flags: {} });
    mocks.apiRequest.mockImplementation(async (url: string, opts?: { method?: string }) =>
      opts?.method === "POST" ? { sent_to: 3 } : { total_notifications: 5, unread_count: 2 });
    wrap(<LegacyNotificationCenterModule />);
    fireEvent.change(await screen.findByLabelText("Notification title"), { target: { value: "Hello" } });
    fireEvent.click(screen.getByRole("button", { name: /Send broadcast/ }));
    await waitFor(() => expect(mocks.apiRequest).toHaveBeenCalledWith("/admin-api/notifications/broadcast/", { method: "POST", body: { title: "Hello", body: "" } }));
    expect(await screen.findByText("Broadcast sent to 3 users")).toBeInTheDocument();
  });

  it("hides the broadcast form without the permission", async () => {
    mocks.getAdminMe.mockResolvedValue({ permissions: ["reports.view"], flags: {} });
    mocks.apiRequest.mockResolvedValue({ total_notifications: 5, unread_count: 2 });
    wrap(<LegacyNotificationCenterModule />);
    expect(await screen.findByText("Total notifications")).toBeInTheDocument();
    expect(screen.queryByLabelText("Notification title")).toBeNull();
  });
});

describe("every classic dashboard tab has a console module", () => {
  /** Tab key of pages/AdminDashboard.tsx -> id of the console module that now holds it. */
  const TAB_TO_MODULE: Record<string, string> = {
    overview: "overview", users: "users", companies: "companies-legacy", talent: "talent", jobs: "jobs",
    verification: "verification", sources: "sources-legacy", scraping: "scraping", matching: "matching",
    "ai-center": "ai-center", rashid: "rashid-usage", interviews: "interviews", automations: "automations",
    notifications: "notification-center", analytics: "analytics-legacy", packages: "packages-legacy",
    security: "security", "search-admin": "search-admin", "system-health": "system-health-legacy",
    settings: "settings-hub", copilot: "copilot", audit: "audit",
  };

  it("the map covers every tab key listed in AdminDashboard.tsx", () => {
    const src = fs.readFileSync(path.resolve(__dirname, "../../AdminDashboard.tsx"), "utf8");
    const block = src.slice(src.indexOf("const ADMIN_TABS"), src.indexOf("function isAdminTab"));
    const tabs = [...block.matchAll(/'([a-z-]+)'/g)].map((m) => m[1]);
    expect(tabs.length).toBeGreaterThan(15);
    expect(tabs.filter((t) => !(t in TAB_TO_MODULE))).toEqual([]);
  });

  it("each mapped module exists in the console registry", () => {
    const ids = new Set(MODULES.map((m) => m.id));
    expect(Object.entries(TAB_TO_MODULE).filter(([, id]) => !ids.has(id))).toEqual([]);
  });
});

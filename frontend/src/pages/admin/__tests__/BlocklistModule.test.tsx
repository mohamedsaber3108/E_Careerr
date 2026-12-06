/** Blocklist console: list, filters, add with category, ATS refusal text, switch off and on, permissions, axe in en and ar. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import axe from "axe-core";

const mocks = vi.hoisted(() => ({
  listBlockedDomains: vi.fn(), addBlockedDomain: vi.fn(), setBlockedDomainActive: vi.fn(), getAdminMe: vi.fn(),
  lang: "en" as "en" | "ar",
}));
vi.mock("@/services/adminBlocklist", async (orig) => ({
  ...(await orig<typeof import("@/services/adminBlocklist")>()),
  listBlockedDomains: mocks.listBlockedDomains, addBlockedDomain: mocks.addBlockedDomain,
  setBlockedDomainActive: mocks.setBlockedDomainActive,
}));
vi.mock("@/services/adminPlane", async (orig) => ({
  ...(await orig<typeof import("@/services/adminPlane")>()), getAdminMe: mocks.getAdminMe,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { MODULES } from "../moduleRegistry";
import { ApiError } from "@/services/client";
import BlocklistModule from "../modules/BlocklistModule";

const wrap = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <BlocklistModule />
    </QueryClientProvider>,
  );

const CATS = ["Job aggregator", "Regional aggregator", "Classifieds with job listings", "Professional network", "Social media", "Other"];
const row = (over = {}) => ({
  uuid: "b1", domain: "jora.com", reason: "Job aggregator: Jora", category: "Job aggregator", note: "Jora (Seek group)",
  is_active: true, wildcard: false, added_by: "", created_at: "2026-12-01T10:00:00Z", last_action: "add",
  last_by: "ops@example.test", last_at: "2026-12-02T09:30:00Z", last_reason: "seen redirecting applicants", ...over,
});
const page = (rows: unknown[], count = rows.length) => ({ count, page: 1, page_size: 25, categories: CATS, results: rows });
const me = (perms: string[]) => ({ id: 1, email: "a@b.c", name: "A", roles: [], permissions: perms, environment: "test", mfa: {}, flags: {} });

async function violations() {
  const result = await axe.run(document.body, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
  return result.violations.map((v) => `${v.id}: ${v.help}`);
}

describe("BlocklistModule", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => typeof m === "function" && "mockReset" in m && m.mockReset());
    mocks.lang = "en";
    mocks.getAdminMe.mockResolvedValue(me(["sources.view", "sources.manage"]));
    mocks.listBlockedDomains.mockResolvedValue(page([row(), row({ uuid: "b2", domain: "indeed.*", wildcard: true, is_active: false, last_action: "deactivate" })]));
  });

  it("shows domains with category, status, who changed it and when", async () => {
    wrap();
    expect(await screen.findAllByTestId("blocklist-row")).toHaveLength(2);
    expect(screen.getByText("jora.com")).toBeInTheDocument();
    expect(screen.getByText("all countries")).toBeInTheDocument();
    expect(screen.getByText(/Added by ops@example.test/)).toBeInTheDocument();
    expect(screen.getAllByText(/seen redirecting applicants/).length).toBeGreaterThan(0);
    expect(screen.getAllByText("Switched off").length).toBeGreaterThan(1);
  });

  it("asks the server for search, category, status and page", async () => {
    mocks.listBlockedDomains.mockResolvedValue(page([row()], 60));
    wrap();
    await screen.findByText("jora.com");
    fireEvent.change(screen.getByLabelText("Search domains"), { target: { value: "jora" } });
    fireEvent.change(screen.getByLabelText("Filter by category"), { target: { value: "Regional aggregator" } });
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "1" } });
    await waitFor(() => expect(mocks.listBlockedDomains).toHaveBeenLastCalledWith(
      { page: "1", page_size: "25", q: "jora", category: "Regional aggregator", active: "1" }));
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(mocks.listBlockedDomains).toHaveBeenLastCalledWith(expect.objectContaining({ page: "2" })));
    expect(screen.getByText("Page 2 of 3")).toBeInTheDocument();
  });

  it("adds a domain with category, note and reason", async () => {
    mocks.addBlockedDomain.mockResolvedValue(row({ domain: "newagg.example.eg" }));
    wrap();
    await screen.findByText("jora.com");
    const add = screen.getByRole("button", { name: "Block domain" });
    expect(add).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/^Domain/), { target: { value: " newagg.example.eg " } });
    fireEvent.change(screen.getByLabelText("Category"), { target: { value: "Regional aggregator" } });
    fireEvent.change(screen.getByLabelText("Note"), { target: { value: "reposts jobs" } });
    fireEvent.change(screen.getByLabelText("Reason for the audit log"), { target: { value: "seen" } });
    fireEvent.click(add);
    await waitFor(() => expect(mocks.addBlockedDomain).toHaveBeenCalledWith(
      { domain: "newagg.example.eg", category: "Regional aggregator", note: "reposts jobs", reason: "seen" }));
    expect(await screen.findByText("Domain added.")).toBeInTheDocument();
  });

  it("shows the ATS refusal clearly, naming the host", async () => {
    mocks.addBlockedDomain.mockRejectedValue(new ApiError(
      "This would block an approved employer ATS host (greenhouse.io).", 409, { errors: { code: "ats_conflict" } }));
    wrap();
    await screen.findByText("jora.com");
    fireEvent.change(screen.getByLabelText(/^Domain/), { target: { value: "greenhouse.io" } });
    fireEvent.change(screen.getByLabelText("Reason for the audit log"), { target: { value: "typo" } });
    fireEvent.click(screen.getByRole("button", { name: "Block domain" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Refused: this would block the employer job platform greenhouse.io");
  });

  it("switches an entry off and on with a reason", async () => {
    mocks.setBlockedDomainActive.mockResolvedValue(row({ is_active: false }));
    wrap();
    const rows = await screen.findAllByTestId("blocklist-row");
    fireEvent.click(within(rows[0]).getByRole("button", { name: "Switch off" }));
    fireEvent.change(await screen.findByRole("textbox", { name: /reason/i }), { target: { value: "not an aggregator" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Switch off" }).pop()!);
    await waitFor(() => expect(mocks.setBlockedDomainActive).toHaveBeenCalledWith("b1", false, "not an aggregator"));
    fireEvent.click(within((await screen.findAllByTestId("blocklist-row"))[1]).getByRole("button", { name: "Switch on" }));
    expect(await screen.findByText("Block indeed.* again")).toBeInTheDocument();
  });

  it("hides every change control without sources.manage", async () => {
    mocks.getAdminMe.mockResolvedValue(me(["sources.view"]));
    wrap();
    await screen.findAllByTestId("blocklist-row");
    await waitFor(() => expect(mocks.getAdminMe).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Block domain" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Switch off" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Switch on" })).toBeNull();
  });

  it("shows an empty state", async () => {
    mocks.listBlockedDomains.mockResolvedValue(page([]));
    wrap();
    expect(await screen.findByText("No domains match.")).toBeInTheDocument();
  });

  it("has no axe violations in English", async () => {
    document.documentElement.dir = "ltr";
    wrap();
    await screen.findAllByTestId("blocklist-row");
    await waitFor(() => expect(screen.getByRole("button", { name: "Block domain" })).toBeInTheDocument());
    expect(await violations()).toEqual([]);
  });

  it("has no axe violations in Arabic (RTL), including the open dialog", async () => {
    mocks.lang = "ar";
    document.documentElement.dir = "rtl";
    wrap();
    const rows = await screen.findAllByTestId("blocklist-row");
    await waitFor(() => expect(screen.getAllByRole("button", { name: "إيقاف الحظر" }).length).toBeGreaterThan(0));
    expect(screen.getByText("مواقع وظائف محظورة")).toBeInTheDocument();
    expect(await violations()).toEqual([]);
    fireEvent.click(within(rows[0]).getByRole("button", { name: "إيقاف الحظر" }));
    await screen.findByRole("dialog");
    expect(await violations()).toEqual([]);
  });

  it("is registered behind sources.view and keeps en and ar keys equal", () => {
    const m = MODULES.find((x) => x.id === "blocklist");
    expect(m?.permission).toBe("sources.view");
    expect(MODULES.filter((x) => x.id === "blocklist")).toHaveLength(1);
    for (const k of ["categories", "actions", "errors"] as const) {
      expect(Object.keys(ar.adminBlocklist[k]).sort()).toEqual(Object.keys(en.adminBlocklist[k]).sort());
    }
    expect(Object.keys(ar.adminBlocklist).sort()).toEqual(Object.keys(en.adminBlocklist).sort());
  });
});

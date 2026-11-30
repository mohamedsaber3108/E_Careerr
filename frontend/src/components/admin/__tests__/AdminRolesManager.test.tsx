/**
 * O19-11.2: roles screen mirrors the server rules (view vs manage, no self
 * change, reason required) and shows the server message on refusal.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, within, waitFor } from "@testing-library/react";
import { AdminRolesManager } from "../AdminRolesManager";
import { ApiError } from "@/services/client";

const mocks = vi.hoisted(() => ({
  fetchRoles: vi.fn(),
  grantRole: vi.fn(),
  revokeRole: vi.fn(),
  searchAdminUsers: vi.fn(),
  lang: "en" as "en" | "ar",
}));

vi.mock("@/services/roles", () => ({
  fetchRoles: mocks.fetchRoles,
  grantRole: mocks.grantRole,
  revokeRole: mocks.revokeRole,
  searchAdminUsers: mocks.searchAdminUsers,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

const ME = 1;
const overview = (canManage: boolean) => ({
  me: ME,
  can_manage: canManage,
  roles: [
    { key: "super_admin", label: "Super Admin", level: 1, permissions: [], grantable: false },
    { key: "admin", label: "Admin", level: 2, permissions: [], grantable: false },
    { key: "analyst", label: "Analyst", level: 4, permissions: ["reports.view"], grantable: true },
  ],
  assignments: [
    { id: 10, user_id: 2, user_email: "mod@example.com", role: "analyst", granted_by_email: "boss@example.com", reason: "cover", created_at: "2026-11-30T10:00:00Z" },
    { id: 11, user_id: ME, user_email: "boss@example.com", role: "analyst", granted_by_email: "", reason: "", created_at: "2026-11-30T10:00:00Z" },
  ],
  implicit: [{ user_id: ME, user_email: "boss@example.com", role: "super_admin", source: "is_superuser" }],
});

describe("AdminRolesManager (O19-11.2)", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => typeof m === "function" && (m as ReturnType<typeof vi.fn>).mockReset());
    mocks.lang = "en";
  });

  it("view only: shows rows and implicit holders, no grant or revoke", async () => {
    mocks.fetchRoles.mockResolvedValue(overview(false));
    render(<AdminRolesManager />);
    expect(await screen.findByText("mod@example.com")).toBeInTheDocument();
    expect(screen.getByText(/Only a Super Admin can give or take them/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Take away" })).toBeNull();
    expect(screen.queryByText("Give a role")).toBeNull();
  });

  it("manage: role list offers only grantable roles; own row cannot be changed", async () => {
    mocks.fetchRoles.mockResolvedValue(overview(true));
    render(<AdminRolesManager />);
    await screen.findByText("mod@example.com");
    const options = within(screen.getByLabelText("Role")).getAllByRole("option").map((o) => o.textContent);
    expect(options).toEqual(["Choose a role", "Analyst"]);
    expect(screen.getAllByRole("button", { name: "Take away" })).toHaveLength(1);
    expect(screen.getByText("You cannot change your own roles.")).toBeInTheDocument();
  });

  it("grant sends user, role and reason, then reloads", async () => {
    mocks.fetchRoles.mockResolvedValue(overview(true));
    mocks.searchAdminUsers.mockResolvedValue([{ id: 5, email: "new@example.com", is_active: true }, { id: ME, email: "boss@example.com", is_active: true }]);
    mocks.grantRole.mockResolvedValue({});
    render(<AdminRolesManager />);
    await screen.findByText("mod@example.com");
    fireEvent.change(screen.getByLabelText("Find user by email"), { target: { value: "new" } });
    fireEvent.click(screen.getByRole("button", { name: "Find" }));
    const mine = await screen.findByRole("radio", { name: /boss@example.com/ });
    expect(mine).toBeDisabled();
    fireEvent.click(screen.getByRole("radio", { name: /new@example.com/ }));
    fireEvent.change(screen.getByLabelText("Role"), { target: { value: "analyst" } });
    fireEvent.click(screen.getByRole("button", { name: "Give role" }));
    expect(await screen.findByText("Write a reason first.")).toBeInTheDocument();
    expect(mocks.grantRole).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "queue cover" } });
    fireEvent.click(screen.getByRole("button", { name: "Give role" }));
    await waitFor(() => expect(mocks.grantRole).toHaveBeenCalledWith(5, "analyst", "queue cover"));
    await waitFor(() => expect(mocks.fetchRoles).toHaveBeenCalledTimes(2));
  });

  it("revoke needs a reason and shows the server refusal text", async () => {
    mocks.fetchRoles.mockResolvedValue(overview(true));
    mocks.revokeRole.mockRejectedValue(new ApiError("The change was not saved because the audit log could not be written. Try again.", 503));
    render(<AdminRolesManager />);
    await screen.findByText("mod@example.com");
    fireEvent.click(screen.getByRole("button", { name: "Take away" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByText("Write a reason first.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Reason for taking the role away"), { target: { value: "left team" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(mocks.revokeRole).toHaveBeenCalledWith(10, "left team"));
    expect(await screen.findByText(/audit log could not be written/)).toBeInTheDocument();
  });

  it("a malformed reply shows the load error with Retry, no crash", async () => {
    mocks.fetchRoles.mockResolvedValue({});
    render(<AdminRolesManager />);
    expect((await screen.findByRole("alert")).textContent).toContain("Could not load the roles.");
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("403 on load says roles.view is missing", async () => {
    mocks.fetchRoles.mockRejectedValue(new ApiError("Forbidden", 403));
    render(<AdminRolesManager />);
    expect((await screen.findByRole("alert")).textContent).toContain("roles.view");
  });

  it("Arabic: title and view-only line in Arabic, RTL", async () => {
    mocks.lang = "ar";
    mocks.fetchRoles.mockResolvedValue(overview(false));
    const { container } = render(<AdminRolesManager />);
    expect(await screen.findByRole("heading", { name: "أدوار المشرفين" })).toBeInTheDocument();
    expect(screen.getByText(/المشرف الأعلى وحده/)).toBeInTheDocument();
    expect(container.querySelector("section")?.getAttribute("dir")).toBe("rtl");
  });
});

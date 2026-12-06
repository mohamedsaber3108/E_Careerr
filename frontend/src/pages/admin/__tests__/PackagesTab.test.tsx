/** P02: add-on, bundle and custom company package editors send a reason and never switch anything on by themselves. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const m = vi.hoisted(() => ({
  listAdminAddons: vi.fn(), createAdminAddon: vi.fn(), patchAdminAddon: vi.fn(),
  listAdminBundles: vi.fn(), patchAdminBundle: vi.fn(),
  listCustomPackages: vi.fn(), createCustomPackage: vi.fn(), assignCustomPackage: vi.fn(),
}));
vi.mock("@/services/adminPricing", () => ({ ...m }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));

import PackagesTab from "../modules/PackagesTab";

const wrap = () =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PackagesTab /></QueryClientProvider>);

beforeEach(() => {
  Object.values(m).forEach((f) => f.mockReset());
  m.listAdminAddons.mockResolvedValue({ addons: [{ uuid: "a1", slug: "addon-featured-boost", name_en: "Featured boost", name_ar: "", audience: "employer", amount: 14900, currency: "EGP", is_active: false, grants: { featured_jobs: 1 }, duration_days: 7 }] });
  m.listAdminBundles.mockResolvedValue({ bundles: [{ uuid: "b1", slug: "sprint", name_en: "Hiring sprint", name_ar: "", amount: 179900, currency: "EGP", is_active: false, items: [{ package: "employer-growth", quantity: 1 }] }] });
  m.listCustomPackages.mockResolvedValue({ packages: [], templates: ["employer-custom-template"] });
  m.createAdminAddon.mockResolvedValue({});
  m.createCustomPackage.mockResolvedValue({});
  m.patchAdminAddon.mockResolvedValue({ approval_id: 5, status: "pending_approval" });
});

describe("PackagesTab", () => {
  it("lists add-ons and the SPRINT bundle as off", async () => {
    wrap();
    expect(await screen.findByText("addon-featured-boost")).toBeInTheDocument();
    expect(await screen.findByText("sprint")).toBeInTheDocument();
    expect(screen.getAllByText("off").length).toBe(2);
  });

  it("asking to switch an add-on on sends a reason and says a second person must approve", async () => {
    wrap();
    fireEvent.click((await screen.findAllByText("Request switch-on"))[0]);
    fireEvent.change(await screen.findByRole("textbox"), { target: { value: "launch" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(m.patchAdminAddon).toHaveBeenCalledWith("a1", { is_active: true, reason: "launch" }));
    expect(await screen.findByText(/Sent for approval #5/)).toBeInTheDocument();
  });

  it("creates an add-on only with a valid slug, price and grants", async () => {
    wrap();
    await screen.findByText("addon-featured-boost");
    const create = screen.getByRole("button", { name: "Create add-on" });
    expect(create).toBeDisabled();
    fireEvent.change(screen.getByLabelText("addon slug"), { target: { value: "addon-x" } });
    fireEvent.change(screen.getByLabelText("addon name"), { target: { value: "X" } });
    fireEvent.change(screen.getByLabelText("new addon price"), { target: { value: "12.50" } });
    fireEvent.change(screen.getByLabelText("new addon grants"), { target: { value: "featured_jobs=2" } });
    expect(create).toBeEnabled();
    fireEvent.click(create);
    fireEvent.change(await screen.findByRole("textbox"), { target: { value: "new" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(m.createAdminAddon).toHaveBeenCalledWith({
      slug: "addon-x", name_en: "X", audience: "individual", amount: 1250, grants: { featured_jobs: 2 }, reason: "new" }));
  });

  it("clones a custom package for a company with edited limits", async () => {
    wrap();
    await screen.findByText("addon-featured-boost");
    const clone = screen.getByRole("button", { name: "Clone from template" });
    expect(clone).toBeDisabled();
    fireEvent.change(screen.getByLabelText("filter company id"), { target: { value: "12" } });
    fireEvent.change(screen.getByLabelText("package name"), { target: { value: "Acme deal" } });
    fireEvent.change(screen.getByLabelText("package limits"), { target: { value: "seats=7" } });
    fireEvent.click(clone);
    fireEvent.change(await screen.findByRole("textbox"), { target: { value: "signed" } });
    fireEvent.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(m.createCustomPackage).toHaveBeenCalledWith({
      company_id: 12, name_en: "Acme deal", limits: { seats: 7 }, assign: true, reason: "signed" }));
  });
});

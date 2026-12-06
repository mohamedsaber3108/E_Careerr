/** The Privacy Center's own text states what export and deletion really do (see docs/go-live/RETENTION.md). */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const mocks = vi.hoisted(() => ({ lang: "en" }));

vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/hooks/use-toast", () => ({ useToast: () => ({ toast: vi.fn() }) }));
vi.mock("@/components/shells/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("@/services/client", () => ({ apiRequest: vi.fn(() => Promise.resolve({})) }));
vi.mock("@/services/auth", () => ({
  requestDataExport: vi.fn(), getDataExportStatus: vi.fn(), requestAccountDeletionGrace: vi.fn(),
  cancelAccountDeletionGrace: vi.fn(), getAccountDeletionStatus: vi.fn(() => Promise.resolve({ pending: false })),
}));
vi.mock("@/services/legal", () => ({
  listConsentPurposes: vi.fn(() => Promise.resolve([])), setConsent: vi.fn(),
  getMarketingPreference: vi.fn(() => Promise.resolve(null)), updateMarketingPreference: vi.fn(),
  openPrivacyRequest: vi.fn(), listPrivacyRequests: vi.fn(() => Promise.resolve([])),
}));

import PrivacyCenter from "../PrivacyCenter";

function open() {
  return render(<MemoryRouter><PrivacyCenter /></MemoryRouter>);
}

describe("Privacy Center text", () => {
  beforeEach(() => {
    mocks.lang = "en";
  });

  it("says what the export contains and how long the file is kept", async () => {
    open();
    expect(await screen.findByText(/kept for 30 days, then removed/)).toBeInTheDocument();
    expect(screen.getByText(/notifications, activity records and orders/)).toBeInTheDocument();
  });

  it("says what deletion removes and what stays", async () => {
    open();
    expect(await screen.findByText(/orders and invoices are kept without personal details/)).toBeInTheDocument();
  });

  it("has the same statements in Arabic", async () => {
    mocks.lang = "ar";
    open();
    expect(await screen.findByText(/يبقى الملف 30 يوماً ثم يُحذف/)).toBeInTheDocument();
    expect(screen.getByText(/وتبقى الطلبات والفواتير دون بيانات شخصية/)).toBeInTheDocument();
  });
});

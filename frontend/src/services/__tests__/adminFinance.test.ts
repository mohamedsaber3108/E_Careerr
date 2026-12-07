/** P09: the finance admin service reads the unwrapped API answer correctly. */
import { describe, it, expect, vi, beforeEach } from "vitest";

const mocks = vi.hoisted(() => ({ answer: null as unknown }));
vi.mock("@/services/client", () => ({ apiRequest: () => Promise.resolve(mocks.answer) }));

import { getPlatformRegistry, getProviderHealth, getSellerStatus, issueRefund } from "@/services/adminFinance";

describe("adminFinance service", () => {
  beforeEach(() => { mocks.answer = null; });

  it("provider health lists providers only, and the seller comes from the same answer", async () => {
    mocks.answer = {
      alexbank: { provider: "alexbank", configured: false, live_enabled: false, missing_secrets: [] },
      seller: { name: null, tax_id: null, address: null, missing: ["name", "tax_id", "address"] },
    };
    expect(Object.keys(await getProviderHealth())).toEqual(["alexbank"]);
    expect((await getSellerStatus())?.missing).toEqual(["name", "tax_id", "address"]);
  });

  it("platform registry accepts the unwrapped list", async () => {
    mocks.answer = [{ code: "C", name: "Career" }];
    expect((await getPlatformRegistry()).map((p) => p.code)).toEqual(["C"]);
  });

  it("a refund above the threshold reports that a second approver is needed", async () => {
    mocks.answer = { approval_required: true, request: "C-REF-20261206-AAAAAAAA" };
    const res = await issueRefund("C-PAY-20261206-BBBBBBBB", "reason");
    expect(res.approval_required).toBe(true);
    expect(res.request).toBe("C-REF-20261206-AAAAAAAA");
  });
});

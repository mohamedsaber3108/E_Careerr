import { describe, it, expect, vi, beforeEach } from "vitest";

const apiRequest = vi.fn();
vi.mock("@/services/client", () => ({ apiRequest: (...args: unknown[]) => apiRequest(...args) }));

import { getApplications } from "../employer";

describe("getApplications", () => {
  beforeEach(() => apiRequest.mockReset());

  it("unwraps the paginated {count, results} answer so applicants show", async () => {
    apiRequest.mockResolvedValue({ count: 1, results: [{ id: 1, user_name: "Quick Applicant" }] });
    expect(await getApplications()).toEqual([{ id: 1, user_name: "Quick Applicant" }]);
  });

  it("still accepts a plain list", async () => {
    apiRequest.mockResolvedValue([{ id: 2 }]);
    expect(await getApplications({ status: "applied" })).toEqual([{ id: 2 }]);
  });
});

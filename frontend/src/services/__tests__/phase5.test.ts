import { describe, it, expect, vi, beforeEach } from "vitest";

vi.mock("../client", () => ({ apiRequest: vi.fn().mockResolvedValue({}) }));

import { apiRequest } from "../client";
import { prepareQuickApply, recordQuickApply } from "../phase5";

describe("quick apply service", () => {
  beforeEach(() => {
    vi.mocked(apiRequest).mockClear();
  });

  it("prepare uses POST (the backend view accepts POST only)", async () => {
    await prepareQuickApply("job-1");
    expect(apiRequest).toHaveBeenCalledWith(
      "/employer/quick-apply/job-1/prepare/",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("record uses POST", async () => {
    await recordQuickApply("job-1");
    expect(apiRequest).toHaveBeenCalledWith(
      "/employer/quick-apply/job-1/record/",
      expect.objectContaining({ method: "POST" }),
    );
  });
});

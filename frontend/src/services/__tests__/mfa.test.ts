import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { apiRequest, getAccessToken } from "../client";
import { login, MfaRequiredError } from "../auth";
import { errorCode } from "../mfa";
import { ApiError } from "../client";

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

describe("staff MFA in the API client", () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("usam_access", "A1");
    localStorage.setItem("usam_refresh", "R1");
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("login throws MfaRequiredError and stores no tokens", async () => {
    localStorage.clear();
    vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      json({ success: true, data: { mfa_required: true, mfa_token: "tok" } }),
    );
    await expect(login("a@b.c", "pw")).rejects.toMatchObject({ mfaToken: "tok" });
    await expect(login("a@b.c", "pw")).rejects.toBeInstanceOf(MfaRequiredError);
    expect(getAccessToken()).toBeFalsy();
  });

  it("step_up_required opens the dialog, then repeats the request once", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json({ success: false, errors: { code: "step_up_required" } }, 403))
      .mockResolvedValueOnce(json({ success: true, data: { ok: 1 } }));
    window.addEventListener(
      "auth:step-up",
      (ev) => (ev as CustomEvent<{ resolve: (ok: boolean) => void }>).detail.resolve(true),
      { once: true },
    );
    const out = await apiRequest<{ ok: number }>("/admin-api/roles/assignments/", { method: "POST", body: { a: 1 } });
    expect(out).toEqual({ ok: 1 });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("step-up cancelled: the 403 is returned as an ApiError and not repeated", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async () =>
        json({ success: false, message: "Confirm", errors: { code: "step_up_required" } }, 403),
      );
    window.addEventListener(
      "auth:step-up",
      (ev) => (ev as CustomEvent<{ resolve: (ok: boolean) => void }>).detail.resolve(false),
      { once: true },
    );
    await expect(apiRequest("/admin-api/roles/assignments/", { method: "POST", body: {} })).rejects.toBeInstanceOf(
      ApiError,
    );
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("mfa_enroll_required fires the enrolment event", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      json({ success: false, errors: { code: "mfa_enroll_required" } }, 403),
    );
    const seen = vi.fn();
    window.addEventListener("auth:mfa-enroll", seen, { once: true });
    await expect(apiRequest("/admin-api/feature-flags/")).rejects.toBeInstanceOf(ApiError);
    expect(seen).toHaveBeenCalled();
  });

  it("errorCode reads errors.code from an ApiError", () => {
    const e = new ApiError("x", 403, { errors: { code: "mfa_required" } });
    expect(errorCode(e)).toBe("mfa_required");
    expect(errorCode(new Error("x"))).toBeNull();
  });
});

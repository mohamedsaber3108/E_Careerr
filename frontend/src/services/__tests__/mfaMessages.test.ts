import { describe, it, expect } from "vitest";
import { ApiError } from "../client";
import { mfaErrorMessage } from "../mfa";

const err = (code: string, extra: Record<string, unknown> = {}) => new ApiError("raw english", 400, { errors: { code, ...extra } });

describe("mfaErrorMessage", () => {
  it("tells the user to wait when the code was already used (EN and AR)", () => {
    expect(mfaErrorMessage(err("code_reused"), false)).toMatch(/Wait for the next code/);
    expect(mfaErrorMessage(err("code_reused"), true)).toMatch(/انتظر الرمز التالي/);
  });

  it("says how long the lock lasts", () => {
    expect(mfaErrorMessage(err("mfa_locked", { retry_after: 900 }), false)).toMatch(/15 minutes/);
    expect(mfaErrorMessage(err("mfa_locked", { retry_after: 120 }), true)).toMatch(/2 دقيقة/);
  });

  it("covers a wrong code and an expired sign-in step", () => {
    expect(mfaErrorMessage(err("bad_code"), false)).toMatch(/not right/);
    expect(mfaErrorMessage(err("mfa_token_invalid"), true)).toMatch(/سجّل الدخول من جديد/);
  });

  it("falls back to the server message for other errors", () => {
    expect(mfaErrorMessage(new ApiError("Server broke", 500, {}), false)).toBe("Server broke");
    expect(mfaErrorMessage(new Error("plain"), true)).toBe("plain");
  });
});

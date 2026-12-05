import { apiRequest, setTokens, ApiError } from "./client";

export interface MfaStatus {
  required: boolean;
  is_staff: boolean;
  enrolled: boolean;
  confirmed: boolean;
  session_verified: boolean;
  step_up_until: string | null;
  recovery_codes_left: number;
  recovery_low: boolean;
  locked_until: string | null;
}

export interface MfaEnrollment {
  secret: string;
  otpauth_uri: string;
}

/** Machine code the backend puts in errors.code (mfa_required, mfa_enroll_required, step_up_required). */
export function errorCode(err: unknown): string | null {
  if (err instanceof ApiError) {
    const code = (err.data as { errors?: { code?: string } } | null)?.errors?.code;
    return code ?? null;
  }
  return null;
}

export const getMfaStatus = () => apiRequest<MfaStatus>("/auth/mfa/status/");

export const startMfaEnrollment = () =>
  apiRequest<MfaEnrollment>("/auth/mfa/enroll/", { method: "POST" });

/** Confirms the first code. The new tokens carry the MFA claim, so they replace the old ones. */
export async function confirmMfa(code: string): Promise<string[]> {
  const data = await apiRequest<{ recovery_codes: string[]; access: string; refresh: string }>(
    "/auth/mfa/confirm/",
    { method: "POST", body: { code } },
  );
  setTokens(data.access, data.refresh);
  return data.recovery_codes;
}

export const stepUp = (code: string) =>
  apiRequest<{ step_up_until: string }>("/auth/mfa/step-up/", { method: "POST", body: { code } });

export async function verifyMfaLogin(mfaToken: string, code: string) {
  const data = await apiRequest<{
    user: import("./auth").AppUser;
    access: string;
    refresh: string;
    recovery_codes_left?: number;
    recovery_low?: boolean;
  }>(
    "/auth/mfa/verify/",
    { method: "POST", body: { mfa_token: mfaToken, code }, auth: false },
  );
  setTokens(data.access, data.refresh);
  return data;
}

/** New set of 8 recovery codes. The old ones stop working. Asks for a fresh code first (step-up). */
export const regenerateRecoveryCodes = () =>
  apiRequest<{ recovery_codes: string[] }>("/auth/mfa/recovery-codes/", { method: "POST" });

/** Plain words for the machine codes the server sends, in the language of the page. */
export function mfaErrorMessage(err: unknown, isAr: boolean): string {
  const code = errorCode(err);
  const retry = err instanceof ApiError ? (err.data as { errors?: { retry_after?: number } } | null)?.errors?.retry_after : undefined;
  const minutes = Math.max(1, Math.ceil((retry ?? 900) / 60));
  switch (code) {
    case "bad_code":
      return isAr ? "الرمز غير صحيح. جرّب مرة أخرى." : "That code is not right. Try again.";
    case "code_reused":
      return isAr ? "هذا الرمز استُخدم للتو. انتظر الرمز التالي (حتى 30 ثانية)." : "That code was just used. Wait for the next code (up to 30 seconds).";
    case "mfa_locked":
      return isAr ? `محاولات خاطئة كثيرة. حاول بعد ${minutes} دقيقة.` : `Too many wrong codes. Try again in ${minutes} minutes.`;
    case "mfa_token_invalid":
      return isAr ? "انتهت صلاحية خطوة الدخول. سجّل الدخول من جديد." : "This sign-in step expired. Sign in again.";
    case "mfa_enroll_required":
      return isAr ? "أعدّ المصادقة الثنائية أولاً." : "Set up two-step sign-in first.";
    default:
      return err instanceof Error ? err.message : String(err);
  }
}

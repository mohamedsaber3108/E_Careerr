import { apiRequest, setTokens, ApiError } from "./client";

export interface MfaStatus {
  required: boolean;
  is_staff: boolean;
  enrolled: boolean;
  confirmed: boolean;
  session_verified: boolean;
  step_up_until: string | null;
  recovery_codes_left: number;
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
  const data = await apiRequest<{ user: import("./auth").AppUser; access: string; refresh: string }>(
    "/auth/mfa/verify/",
    { method: "POST", body: { mfa_token: mfaToken, code }, auth: false },
  );
  setTokens(data.access, data.refresh);
  return data;
}

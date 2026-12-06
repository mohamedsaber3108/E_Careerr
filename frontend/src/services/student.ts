import { apiRequest } from "./client";

/** Spec 07 R4: the signed-in customer's student verification. Works only while the `promotions` switch is on. */
export interface MyStudentVerification {
  verification: { status: "pending" | "approved" | "rejected"; institution: string; expires_at: string | null; note: string; has_evidence: boolean; created_at: string } | null;
  verified: boolean;
}

export const MAX_EVIDENCE_BYTES = 5 * 1024 * 1024;
export const EVIDENCE_ACCEPT = ".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png";

export const getMyStudentVerification = () => apiRequest<MyStudentVerification>("/payments/student-verification/");

export const submitStudentVerification = (institution: string, evidence: File) => {
  const formData = new FormData();
  formData.append("institution", institution);
  formData.append("evidence", evidence);
  return apiRequest<unknown>("/payments/student-verification/", { method: "POST", formData });
};

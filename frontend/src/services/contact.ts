import { ApiError, apiRequest } from "@/services/client";

export type ContactTopic = "general" | "quote" | "support" | "employers" | "billing" | "partnerships";

export interface ContactPayload {
  name: string;
  email: string;
  topic: ContactTopic;
  message: string;
  locale: "en" | "ar";
  /** Honeypot: real visitors never fill it. */
  website?: string;
}

export interface ContactResult {
  ok: boolean;
  /** Set when ok is false: invalid (see `fields`), throttled (429) or unavailable (anything else). */
  kind?: "invalid" | "throttled" | "unavailable";
  fields?: Record<string, string[]>;
}

/** POST /api/v1/core/contact/ (public, throttled, validated on the server). */
export async function sendContactMessage(payload: ContactPayload): Promise<ContactResult> {
  try {
    await apiRequest("/core/contact/", { method: "POST", body: payload, auth: false });
    return { ok: true };
  } catch (e) {
    if (e instanceof ApiError) {
      if (e.status === 400) {
        const fields = ((e.data as { errors?: Record<string, string[]> } | undefined)?.errors ?? {}) as Record<string, string[]>;
        return { ok: false, kind: "invalid", fields };
      }
      if (e.status === 429) return { ok: false, kind: "throttled" };
    }
    return { ok: false, kind: "unavailable" };
  }
}

import { apiRequest } from "./client";

/** Admin API for Rashid's brain (spec 05). Every write carries a reason that is saved in the audit log. */
const R = "/rashid/admin";

export interface KbDocRow {
  id: number;
  collection: string;
  title: string;
  language: "en" | "ar";
  source_label: string;
  source_url: string;
  as_of: string | null;
  version: number;
  is_active: boolean;
  passages: number;
  updated_at: string;
  content?: string;
  versions?: { version: number; title: string; created_at: string; changed_by: string }[];
}
export interface KbCollection {
  kind: string;
  title_en: string;
  title_ar: string;
  is_active: boolean;
  documents: KbDocRow[];
}

export const getKnowledge = () => apiRequest<{ collections: KbCollection[] }>(`${R}/knowledge/`);
export const getKnowledgeDoc = (id: number) => apiRequest<KbDocRow>(`${R}/knowledge/${id}/`);

export interface KbDocInput {
  collection: string;
  title: string;
  language: "en" | "ar";
  content: string;
  source_label?: string;
  source_url?: string;
  as_of?: string;
}
export const createKnowledgeDoc = (body: KbDocInput, reason: string) =>
  apiRequest<KbDocRow>(`${R}/knowledge/`, { method: "POST", body: { ...body, reason } });

export const uploadKnowledgeDoc = (file: File, body: Omit<KbDocInput, "content">, reason: string) => {
  const fd = new FormData();
  Object.entries({ ...body, reason }).forEach(([k, v]) => v !== undefined && fd.append(k, String(v)));
  fd.append("file", file);
  return apiRequest<KbDocRow>(`${R}/knowledge/`, { method: "POST", formData: fd });
};

export const updateKnowledgeDoc = (id: number, body: Partial<KbDocInput> & { is_active?: boolean }, reason: string) =>
  apiRequest<KbDocRow>(`${R}/knowledge/${id}/`, { method: "PATCH", body: { ...body, reason } });

export const restoreKnowledgeVersion = (id: number, version: number, reason: string) =>
  apiRequest<KbDocRow>(`${R}/knowledge/${id}/restore/`, { method: "POST", body: { version, reason } });

export const setKnowledgeCollectionActive = (kind: string, is_active: boolean, reason: string) =>
  apiRequest<{ kind: string; is_active: boolean }>(`${R}/knowledge/collections/${kind}/`, {
    method: "PATCH", body: { is_active, reason },
  });

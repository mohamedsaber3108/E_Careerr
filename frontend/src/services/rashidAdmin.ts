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
  /** set when the document was built from platform data, e.g. "company:<uuid>" */
  source_key?: string;
  built?: boolean;
  /** the builder switched it off because its source no longer qualifies */
  retired?: boolean;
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

// ── dynamic rules ────────────────────────────────────────────────────────
export interface RashidRuleRow {
  id: number;
  name: string;
  instruction: string;
  condition: Record<string, unknown>;
  priority: number;
  audience: string;
  language: string;
  is_active: boolean;
  updated_at: string;
}
export interface RashidRuleInput {
  name: string;
  instruction: string;
  condition: Record<string, unknown>;
  priority: number;
  audience: string;
  language: string;
}
export const getRashidRules = () =>
  apiRequest<{ rules: RashidRuleRow[]; fields: string[]; audiences: string[]; languages: string[] }>(`${R}/rules/`);
export const createRashidRule = (body: RashidRuleInput, reason: string) =>
  apiRequest<RashidRuleRow>(`${R}/rules/`, { method: "POST", body: { ...body, reason } });
export const updateRashidRule = (id: number, body: Partial<RashidRuleInput> & { is_active?: boolean }, reason: string) =>
  apiRequest<RashidRuleRow>(`${R}/rules/${id}/`, { method: "PATCH", body: { ...body, reason } });
export const testRashidRules = (body: { message: string; role?: string; language?: string; state?: Record<string, unknown> }) =>
  apiRequest<{ applied: RashidRuleRow[]; prompt_block: string; state: Record<string, unknown> }>(
    `${R}/rules/test/`, { method: "POST", body },
  );

export const setKnowledgeCollectionActive = (kind: string, is_active: boolean, reason: string) =>
  apiRequest<{ kind: string; is_active: boolean }>(`${R}/knowledge/collections/${kind}/`, {
    method: "PATCH", body: { is_active, reason },
  });

export type KbBuildKind = "skills_taxonomy" | "salary_data" | "company_facts" | "platform_help";
export type KbBuildCounts = { created: number; updated: number; unchanged: number; retired: number };
/** Build collections from platform data (needs the rashid_kb_builder switch). Safe to repeat. */
export const buildKnowledge = (kinds: KbBuildKind[] | null, reason: string) =>
  apiRequest<{ result: Record<string, KbBuildCounts> }>(`${R}/knowledge/build/`, {
    method: "POST", body: kinds ? { kinds, reason } : { reason },
  });

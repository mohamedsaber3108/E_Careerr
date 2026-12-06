import { apiRequest } from "./client";

const C = "/admin-api/cms/blocks";

export type CmsStatus = "draft" | "approved" | "published";
export type CmsContent = Record<string, unknown>;

export interface CmsVersion {
  number: number;
  status: CmsStatus;
  ai_generated: boolean;
  note: string;
  created_at: string;
  created_by: string;
  approved_by: string;
  published_by: string;
  published_at: string | null;
  publish_at: string | null;
  content_en: CmsContent;
  content_ar: CmsContent;
}

export interface CmsBlock {
  uuid: string;
  page: string;
  key: string;
  title: string;
  live_version: number | null;
  latest_version: number | null;
  latest_status: CmsStatus | null;
  updated_at: string;
  versions?: CmsVersion[];
}

export interface CmsPaged {
  count: number;
  page: number;
  page_size: number;
  results: CmsBlock[];
}

export interface CmsDraftInput {
  content_en: CmsContent;
  content_ar: CmsContent;
  note?: string;
}

export const listBlocks = (page?: string) =>
  apiRequest<CmsPaged>(`${C}/`, { params: page ? { page } : {} });
export const getBlock = (uuid: string) => apiRequest<CmsBlock>(`${C}/${uuid}/`);
export const createBlock = (body: CmsDraftInput & { page: string; key: string; title?: string }) =>
  apiRequest<CmsBlock>(`${C}/`, { method: "POST", body });
export const addVersion = (uuid: string, body: CmsDraftInput & { publish_at?: string }) =>
  apiRequest<CmsVersion>(`${C}/${uuid}/versions/`, { method: "POST", body });
export const approveVersion = (uuid: string, number: number) =>
  apiRequest<CmsVersion>(`${C}/${uuid}/versions/${number}/approve/`, { method: "POST", body: {} });
export const publishVersion = (uuid: string, number: number, reason: string, publish_at?: string) =>
  apiRequest<CmsVersion>(`${C}/${uuid}/versions/${number}/publish/`, {
    method: "POST", body: publish_at ? { reason, publish_at } : { reason },
  });
export const rollbackBlock = (uuid: string, number: number, reason: string) =>
  apiRequest<CmsVersion>(`${C}/${uuid}/rollback/`, { method: "POST", body: { number, reason } });

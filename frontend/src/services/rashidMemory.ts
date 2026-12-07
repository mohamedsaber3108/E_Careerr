import { apiRequest } from "./client";

/** What Rashid remembers about the signed-in user (spec 05 task 4). */
export interface MemoryItem {
  id: number;
  kind: "goal" | "advice" | "progress";
  text: string;
  created_at: string;
  /** false when the note is older than max_age_days: kept for you to see, never used by Rashid */
  in_use?: boolean;
}
export const listMemory = () => apiRequest<{ items: MemoryItem[]; max_age_days?: number }>("/rashid/memory/");
export const forgetMemory = (id: number) => apiRequest<{ deleted: number }>(`/rashid/memory/${id}/`, { method: "DELETE" });
export const forgetAllMemory = () => apiRequest<{ deleted: number }>("/rashid/memory/", { method: "DELETE" });

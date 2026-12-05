import { apiRequest } from "./client";

/** What Rashid remembers about the signed-in user (spec 05 task 4). */
export interface MemoryItem {
  id: number;
  kind: "goal" | "advice" | "progress";
  text: string;
  created_at: string;
}
export const listMemory = () => apiRequest<{ items: MemoryItem[] }>("/rashid/memory/");
export const forgetMemory = (id: number) => apiRequest<{ deleted: number }>(`/rashid/memory/${id}/`, { method: "DELETE" });
export const forgetAllMemory = () => apiRequest<{ deleted: number }>("/rashid/memory/", { method: "DELETE" });

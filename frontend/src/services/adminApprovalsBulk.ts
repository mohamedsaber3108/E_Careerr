import { apiRequest } from "./client";

/** P01: approve or reject many AI drafts of one type with one reason (POST /admin-api/approvals/bulk-decide/). */
export interface BulkDecideResult {
  action: string;
  requested: number;
  decided: number;
  refused: Record<string, number>;
}

export const BULK_MAX = 500;

export const bulkDecideApprovals = (
  action: string, approve: boolean, note: string, target: { ids: number[] } | { all_pending: true },
) => apiRequest<BulkDecideResult>("/admin-api/approvals/bulk-decide/", {
  method: "POST", body: { action, approve, note, ...target },
});

import { apiRequest } from "./client";

/** P01: console home tiles (GET /admin-api/home/). The server sends only the tiles the staff member may see. */
export interface HomeTiles {
  users?: { total: number; new_7d: number; module: string; error?: boolean };
  jobs?: { active: number; verified_direct: number; verified_pct: number | null; module: string; error?: boolean };
  sources?: { active: number; paused: number; failing: number; module: string; error?: boolean };
  alerts?: { open: number; critical: number; module: string; error?: boolean };
  ai?: { today_usd: number; month_usd: number; monthly_budget_usd: number | null; module: string; error?: boolean };
  payments?: { enabled: boolean; module: string; error?: boolean };
  approvals?: { pending: number; module: string; error?: boolean };
  issues?: { open: number; critical: number; module: string; error?: boolean };
  revenue?: {
    payments_enabled: boolean; currency: string; net_30d: number; gross_30d: number; refunded_30d: number;
    paid_orders_30d: number; mrr: number; active_subscriptions: number; reconciliation_alert_open: boolean;
    module: string; error?: boolean;
  };
}

export const getHomeTiles = () => apiRequest<{ tiles: HomeTiles; generated_at: string }>("/admin-api/home/");

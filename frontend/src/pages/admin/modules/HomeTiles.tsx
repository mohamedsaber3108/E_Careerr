import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Activity, Banknote, Bell, Briefcase, Bug, ClipboardCheck, CreditCard, Database, Sparkles, Users, type LucideIcon } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { getHomeTiles, type HomeTiles } from "@/services/adminHome";
import { num, useIsAr } from "./common";

/**
 * P01: live counts at the top of the console home (Overview). The server sends a tile only when the staff member holds
 * its permission, so a missing tile is simply not drawn. Each tile links to its module. Refreshes every 60 seconds,
 * the same time the server keeps its answer.
 */
type Row = { key: keyof HomeTiles; icon: LucideIcon; title: [string, string]; body: (t: any, ar: boolean) => string; sub?: (t: any, ar: boolean) => string };

const money = (n: number, ar: boolean) => `$${n.toLocaleString(ar ? "ar-EG" : "en-GB", { maximumFractionDigits: 2 })}`;

const ROWS: Row[] = [
  { key: "users", icon: Users, title: ["Users", "المستخدمون"],
    body: (t, ar) => num(t.total, ar), sub: (t, ar) => (ar ? `${num(t.new_7d, true)} جديد خلال 7 أيام` : `${num(t.new_7d, false)} new in 7 days`) },
  { key: "jobs", icon: Briefcase, title: ["Active jobs", "الوظائف النشطة"],
    body: (t, ar) => num(t.active, ar),
    sub: (t, ar) => (t.verified_pct == null ? (ar ? "لا توجد وظائف معروضة" : "No listed jobs")
      : ar ? `${num(t.verified_pct, true)}٪ برابط تقديم مباشر موثّق` : `${num(t.verified_pct, false)}% with a verified direct link`) },
  { key: "sources", icon: Database, title: ["Sources", "المصادر"],
    body: (t, ar) => (ar ? `${num(t.active, true)} نشط` : `${num(t.active, false)} active`),
    sub: (t, ar) => (ar ? `${num(t.paused, true)} متوقف · ${num(t.failing, true)} فاشل` : `${num(t.paused, false)} paused · ${num(t.failing, false)} failing`) },
  { key: "alerts", icon: Bell, title: ["Open alerts", "التنبيهات المفتوحة"],
    body: (t, ar) => num(t.open, ar), sub: (t, ar) => (ar ? `${num(t.critical, true)} حرج` : `${num(t.critical, false)} critical`) },
  { key: "ai", icon: Sparkles, title: ["AI spend today", "إنفاق الذكاء الاصطناعي اليوم"],
    body: (t, ar) => money(t.today_usd, ar),
    sub: (t, ar) => (t.monthly_budget_usd == null
      ? (ar ? `هذا الشهر ${money(t.month_usd, true)} (بلا ميزانية)` : `This month ${money(t.month_usd, false)} (no budget set)`)
      : ar ? `هذا الشهر ${money(t.month_usd, true)} من ${money(t.monthly_budget_usd, true)}` : `This month ${money(t.month_usd, false)} of ${money(t.monthly_budget_usd, false)}`) },
  { key: "payments", icon: CreditCard, title: ["Payments", "المدفوعات"],
    body: (t, ar) => (t.enabled ? (ar ? "المدفوعات مفعّلة" : "Payments on") : (ar ? "المدفوعات متوقفة" : "Payments off")) },
  { key: "approvals", icon: ClipboardCheck, title: ["Pending approvals", "موافقات معلّقة"],
    body: (t, ar) => num(t.pending, ar) },
  { key: "issues", icon: Bug, title: ["Open issues", "المشكلات المفتوحة"],
    body: (t, ar) => num(t.open, ar), sub: (t, ar) => (ar ? `${num(t.critical, true)} حرج` : `${num(t.critical, false)} critical`) },
  { key: "revenue", icon: Banknote, title: ["Net revenue, 30 days", "صافي الإيرادات خلال 30 يوماً"],
    body: (t, ar) => `${num(Math.round(t.net_30d / 100), ar)} ${t.currency}`,
    sub: (t, ar) => (t.reconciliation_alert_open
      ? (ar ? "يوجد عدم تطابق مفتوح في التسوية" : "Open reconciliation mismatch")
      : ar ? `${num(t.paid_orders_30d, true)} طلب مدفوع · ${num(t.active_subscriptions, true)} اشتراك نشط`
        : `${num(t.paid_orders_30d, false)} paid orders · ${num(t.active_subscriptions, false)} active subscriptions`) },
];

export function HomeTilesGrid() {
  const isAr = useIsAr();
  const q = useQuery({ queryKey: ["admin", "home-tiles"], queryFn: getHomeTiles, refetchInterval: 60000, retry: false });
  const tiles = q.data?.tiles;
  if (q.isLoading || q.isError || !tiles) return null;
  const rows = ROWS.filter((r) => tiles[r.key]);
  if (rows.length === 0) return null;

  return (
    <section aria-label={isAr ? "ملخص مباشر" : "Live summary"} className="mb-6">
      <h2 className="mb-3 flex items-center gap-2 text-sm font-medium text-muted-foreground">
        <Activity className="h-4 w-4" aria-hidden="true" /> {isAr ? "ملخص مباشر" : "Live summary"}
      </h2>
      <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {rows.map((r) => {
          const t = tiles[r.key] as any;
          const Icon = r.icon;
          return (
            <li key={r.key}>
              <Link to={`/admin/console/${t.module}`} className="block rounded-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                <Card className="h-full transition-colors hover:bg-muted/50">
                  <CardContent className="space-y-1 p-4">
                    <p className="flex items-center gap-2 text-xs text-muted-foreground">
                      <Icon className="h-4 w-4" aria-hidden="true" /> {isAr ? r.title[1] : r.title[0]}
                    </p>
                    {t.error ? (
                      <p className="text-sm text-destructive">{isAr ? "تعذّر التحميل" : "Could not load"}</p>
                    ) : (
                      <>
                        <p className="text-2xl font-semibold">{r.body(t, isAr)}</p>
                        {r.sub && <p className="text-xs text-muted-foreground">{r.sub(t, isAr)}</p>}
                      </>
                    )}
                  </CardContent>
                </Card>
              </Link>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

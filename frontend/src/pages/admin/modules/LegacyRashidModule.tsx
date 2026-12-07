import { useQuery } from "@tanstack/react-query";
import { Bot } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { apiRequest } from "@/services/client";
import { StateBox, num, useIsAr } from "./common";

/**
 * Rashid usage and AI cost, moved out of the classic admin dashboard (spec 01 task 5, RashidTab).
 * Read only; same endpoints as before: GET /admin-api/rashid/stats/ and /admin-api/ai-costs/.
 */
interface RashidStats {
  total_conversations?: number;
  today_ai_costs?: { cost?: number; calls?: number };
  by_mode?: Record<string, number>;
  recent_conversations?: { id?: number; user_email: string; mode: string; title?: string }[];
}
interface AiCosts { feature_costs?: Record<string, number | string> }

const label = (s: string) => s.replace(/_/g, " ");

export default function LegacyRashidModule() {
  const isAr = useIsAr();
  const q = useQuery({
    queryKey: ["admin", "rashid-usage"],
    queryFn: async () => {
      const [stats, costs] = await Promise.all([
        apiRequest<RashidStats>("/admin-api/rashid/stats/").catch(() => null),
        apiRequest<AiCosts>("/admin-api/ai-costs/").catch(() => null),
      ]);
      return { stats, costs };
    },
  });
  const s = q.data?.stats;
  const costs = q.data?.costs?.feature_costs;
  const cost = s?.today_ai_costs?.cost;
  const cards = [
    { label: isAr ? "إجمالي المحادثات" : "Total conversations", value: s?.total_conversations != null ? num(s.total_conversations, isAr) : "—" },
    { label: isAr ? "تكلفة الذكاء الاصطناعي اليوم" : "Today's AI cost", value: cost != null ? `$${cost.toFixed(2)}` : "—" },
    { label: isAr ? "طلبات الذكاء الاصطناعي اليوم" : "Today's AI calls", value: s?.today_ai_costs?.calls != null ? num(s.today_ai_costs.calls, isAr) : "—" },
  ];

  return (
    <section aria-labelledby="rs-h" className="space-y-4">
      <div className="flex items-center gap-3">
        <Bot className="h-5 w-5 text-primary" aria-hidden="true" />
        <h2 id="rs-h" className="text-lg font-semibold">{isAr ? "استخدام رشيد" : "Rashid usage"}</h2>
      </div>
      <StateBox loading={q.isLoading} error={q.error}>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
          {cards.map((c) => (
            <Card key={c.label}><CardContent className="p-5">
              <p className="text-xs text-muted-foreground">{c.label}</p>
              <p className="mt-1 text-2xl font-semibold">{c.value}</p>
            </CardContent></Card>
          ))}
        </div>
        {s?.by_mode && Object.keys(s.by_mode).length > 0 && (
          <Card><CardContent className="space-y-2 p-5">
            <h3 className="font-medium">{isAr ? "المحادثات حسب النمط" : "Conversations by mode"}</h3>
            {(Object.entries(s.by_mode) as [string, number][]).map(([mode, count]) => (
              <div key={mode} className="flex items-center justify-between border-b py-2 last:border-0">
                <span className="text-sm capitalize">{label(mode)}</span>
                <Badge variant="secondary">{num(count, isAr)}</Badge>
              </div>
            ))}
          </CardContent></Card>
        )}
        {(s?.recent_conversations?.length ?? 0) > 0 && (
          <Card><CardContent className="space-y-2 p-5">
            <h3 className="font-medium">{isAr ? "أحدث المحادثات" : "Recent conversations"}</h3>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead><tr className="border-b">
                  <th className="p-3 text-start font-medium">{isAr ? "المستخدم" : "User"}</th>
                  <th className="p-3 text-start font-medium">{isAr ? "النمط" : "Mode"}</th>
                  <th className="p-3 text-start font-medium">{isAr ? "العنوان" : "Title"}</th>
                </tr></thead>
                <tbody>
                  {s!.recent_conversations!.map((c, i) => (
                    <tr key={c.id ?? i} className="border-b last:border-0">
                      <td className="p-3"><bdi>{c.user_email}</bdi></td>
                      <td className="p-3"><Badge variant="outline" className="text-[10px]">{c.mode}</Badge></td>
                      <td className="max-w-[200px] truncate p-3 text-muted-foreground">{c.title || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent></Card>
        )}
        <Card><CardContent className="space-y-2 p-5">
          <h3 className="font-medium">{isAr ? "تكلفة ميزات الذكاء الاصطناعي" : "AI feature costs"}</h3>
          {costs && Object.keys(costs).length > 0 ? (
            Object.entries(costs).map(([feature, value]) => (
              <div key={feature} className="flex items-center justify-between border-b py-2 last:border-0">
                <span className="text-sm capitalize">{label(feature)}</span>
                <Badge variant="secondary">${typeof value === "number" ? value.toFixed(4) : String(value)}</Badge>
              </div>
            ))
          ) : (
            <p className="text-sm text-muted-foreground">{isAr ? "لا توجد بيانات تكلفة." : "No AI cost data available."}</p>
          )}
        </CardContent></Card>
      </StateBox>
    </section>
  );
}

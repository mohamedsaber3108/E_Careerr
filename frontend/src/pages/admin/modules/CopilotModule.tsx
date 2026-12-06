import { useState, useRef, useEffect } from "react";
import { CalendarClock, ClipboardCheck, Loader2, MessageSquare, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { apiRequest } from "@/services/client";
import { useIsAr } from "./common";

export interface CopilotApproval { id: number; summary: string; status: string; risk: string }
export interface CopilotDuty {
  key: string; title: string; schedule: string; last_run: string | null; last_report: string;
}
interface Msg { role: "user" | "assistant"; content: string; approvals?: CopilotApproval[] }

/** Where the human is, sent with every question so the agent knows the current module and record (spec 05 R7.1). */
export interface CopilotContext { module?: string; record?: string }

export const APPROVALS_PATH = "/admin/console/approvals";

/** Scheduled duties: what runs by itself (daily or weekly), when it last ran, and its latest report. Reports only. */
function Duties() {
  const isAr = useIsAr();
  const [duties, setDuties] = useState<CopilotDuty[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState(false);

  useEffect(() => {
    let live = true;
    apiRequest<{ duties: CopilotDuty[] }>("/admin-api/copilot/duties/")
      .then((d) => live && setDuties(d?.duties ?? []))
      .catch(() => live && setErr(true));
    return () => { live = false; };
  }, []);

  const runNow = async (key: string) => {
    setBusy(key);
    try {
      const d = await apiRequest<{ report: string }>("/admin-api/copilot/duties/", { method: "POST", body: { duty: key } });
      setDuties((prev) => prev?.map((x) => (x.key === key ? { ...x, last_report: d?.report ?? "", last_run: new Date().toISOString() } : x)) ?? prev);
      setOpen(key);
    } catch {
      setErr(true);
    } finally {
      setBusy(null);
    }
  };

  if (err && !duties) return null;
  if (!duties || duties.length === 0) return null;
  return (
    <div className="rounded-lg border p-3 space-y-2" data-testid="copilot-duties">
      <h3 className="flex items-center gap-2 text-sm font-semibold">
        <CalendarClock className="h-4 w-4" /> {isAr ? "المهام المجدولة" : "Scheduled duties"}
      </h3>
      <ul className="space-y-1.5 text-sm">
        {duties.map((d) => (
          <li key={d.key} className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{d.title}</span>
              <Badge variant="outline" className="text-[10px]">
                {d.schedule === "weekly" ? (isAr ? "أسبوعيًا" : "weekly") : (isAr ? "يوميًا" : "daily")}
              </Badge>
              <span className="text-xs text-muted-foreground">
                {d.last_run ? new Date(d.last_run).toLocaleString(isAr ? "ar-EG" : undefined) : (isAr ? "لم تعمل بعد" : "not run yet")}
              </span>
              <Button size="sm" variant="ghost" className="h-7 px-2" onClick={() => setOpen(open === d.key ? null : d.key)} disabled={!d.last_report}>
                {open === d.key ? (isAr ? "إخفاء التقرير" : "Hide report") : (isAr ? "التقرير" : "Report")}
              </Button>
              <Button size="sm" variant="outline" className="h-7 px-2" disabled={busy === d.key} onClick={() => void runNow(d.key)}>
                {busy === d.key ? <Loader2 className="h-3 w-3 animate-spin" /> : (isAr ? "شغّلها الآن" : "Run now")}
              </Button>
            </div>
            {open === d.key && d.last_report && (
              <pre className="whitespace-pre-wrap rounded-md bg-muted p-2 text-xs" dir="auto">{d.last_report}</pre>
            )}
          </li>
        ))}
      </ul>
      <p className="text-xs text-muted-foreground">
        {isAr ? "تنتج هذه المهام تقارير ومسودات فقط ولا تغيّر أي شيء." : "Duties produce reports and drafts only. They change nothing."}
      </p>
    </div>
  );
}

/** The admin copilot chat. Used on its own page and docked beside every other module. */
export function CopilotPanel({ context, height = "60vh", showDuties = true, onOpenApproval }: {
  context?: CopilotContext; height?: string; showDuties?: boolean; onOpenApproval?: (id: number) => void;
}) {
  const [messages, setMessages] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [isProcessing, setIsProcessing] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const isAr = useIsAr();

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView?.({ behavior: "smooth" });
  }, [messages]);

  const sendMessage = async () => {
    const text = input.trim();
    if (!text || isProcessing) return;
    setInput("");
    setMessages((prev) => [...prev, { role: "user", content: text }]);
    setIsProcessing(true);

    try {
      const ctx: Record<string, string> = {};
      if (context?.module) ctx.module = context.module;
      if (context?.record) ctx.record = context.record;
      const data = await apiRequest<{ response?: string; approvals?: CopilotApproval[] }>("/admin-api/copilot/chat/", {
        method: "POST",
        body: { message: text, context: ctx },
      });
      setMessages((prev) => [...prev, {
        role: "assistant",
        content: data?.response || (isAr ? "لا توجد استجابة." : "No response."),
        approvals: data?.approvals ?? [],
      }]);
    } catch {
      setMessages((prev) => [...prev, { role: "assistant", content: isAr ? "عذرًا، المساعد الذكي غير متاح حاليًا." : "Sorry, the copilot is unavailable right now." }]);
    } finally {
      setIsProcessing(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <MessageSquare className="h-5 w-5 text-primary" />
        <h2 className="text-heading-3">{isAr ? "مساعد الإدارة الذكي" : "Admin Copilot"}</h2>
        <Badge variant="secondary" className="text-[10px]">{isAr ? "مدعوم بالذكاء الاصطناعي" : "AI-powered"}</Badge>
        {context?.module && (
          <Badge variant="outline" className="text-[10px]" data-testid="copilot-context">
            {isAr ? "الصفحة" : "Page"}: {context.module}{context.record ? ` · ${context.record}` : ""}
          </Badge>
        )}
      </div>
      <Card className="flex flex-col" style={{ height }}>
        <CardContent className="flex-1 overflow-y-auto p-4 space-y-3">
          {messages.length === 0 && (
            <div className="text-center text-muted-foreground py-12">
              <MessageSquare className="h-10 w-10 mx-auto mb-3 text-muted-foreground/30" />
              <p className="text-body font-medium">{isAr ? "اسأل عن صحة المنصة أو حالة الجمع أو تكاليف الذكاء الاصطناعي أو حالات شاذة في التحقق." : "Ask about platform health, scraping status, AI costs, or verification anomalies."}</p>
              <p className="text-caption mt-1">{isAr ? "لا يغيّر المساعد أي شيء بنفسه. يقترح الطلب ثم يوافق عليه مسؤول آخر في الموافقات." : "The copilot never changes anything itself. It files a request and a second admin approves it in Approvals."}</p>
            </div>
          )}
          {messages.map((msg, i) => (
            <div key={i} className={`flex flex-col gap-1.5 ${msg.role === "user" ? "items-end" : "items-start"}`}>
              <div className={`max-w-[80%] rounded-xl px-4 py-2.5 text-sm whitespace-pre-wrap ${
                msg.role === "user"
                  ? "bg-primary text-primary-foreground"
                  : "bg-card border"
              }`} dir="auto">
                {msg.content}
              </div>
              {msg.approvals?.map((a) => (
                <a
                  key={a.id}
                  href={`${APPROVALS_PATH}?id=${a.id}`}
                  onClick={(e) => { if (onOpenApproval) { e.preventDefault(); onOpenApproval(a.id); } }}
                  className="flex max-w-[80%] items-center gap-2 rounded-lg border border-primary/40 bg-primary/5 px-3 py-2 text-xs underline-offset-2 hover:underline"
                  data-testid="copilot-approval-link"
                >
                  <ClipboardCheck className="h-4 w-4 shrink-0" />
                  <span>
                    {isAr ? `طلب موافقة #${a.id} بانتظار مسؤول آخر` : `Approval request #${a.id} is waiting for a second admin`}: {a.summary}
                  </span>
                </a>
              ))}
            </div>
          ))}
          {isProcessing && (
            <div className="flex justify-start">
              <div className="bg-card border rounded-xl px-4 py-2.5">
                <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
              </div>
            </div>
          )}
          <div ref={messagesEndRef} />
        </CardContent>
        <div className="border-t p-3 flex gap-2">
          <Input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={isAr ? "اسأل المساعد..." : "Ask the copilot..."}
            onKeyDown={(e) => e.key === "Enter" && !e.shiftKey && sendMessage()}
            disabled={isProcessing}
            className="rounded-xl"
          />
          <Button onClick={sendMessage} disabled={isProcessing || !input.trim()} size="icon" className="shrink-0" aria-label={isAr ? "إرسال" : "Send"}>
            <Send className="h-4 w-4 rtl:-scale-x-100" />
          </Button>
        </div>
      </Card>
      {showDuties && <Duties />}
    </div>
  );
}

export default function CopilotTab({ context }: { context?: CopilotContext }) {
  return <CopilotPanel context={context ?? { module: "copilot" }} />;
}

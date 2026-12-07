import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { ApiError } from "@/services/client";
import {
  createAiCredential, deleteAiBudget, deleteAiCredential, deleteAiRoute, getAiConfig, getAiUsage, saveAiBudget,
  saveAiRoute, setAiEnabled, testAiCredential, testAiRoutes, updateAiCredential,
  type AiConfig, type AiCredential, type AiRouteTestResult, type AiTestResult,
} from "@/services/adminPlane";
import { ReasonDialog, StateBox, errorText, useIsAr, when } from "./common";

const select = "rounded-md border bg-background px-2 py-2 text-sm";

function TestResult({ r }: { r: AiTestResult }) {
  const isAr = useIsAr();
  return (
    <p role="status" className={`text-sm ${r.ok ? "text-success" : "text-destructive"}`}>
      {r.ok ? (isAr ? "نجح الاتصال" : "Connection works") : (isAr ? "فشل الاتصال" : "Connection failed")}
      {" · "}{r.provider} · {r.model} · {r.latency_ms} ms{r.error ? ` · ${r.error}` : ""}
    </p>
  );
}

/** Add a credential, or replace the key of one. The key field is always empty: the key never comes back. */
function CredentialForm({ cfg, replace, onDone }: { cfg: AiConfig; replace: AiCredential | null; onDone: () => void }) {
  const isAr = useIsAr();
  const [provider, setProvider] = useState(replace?.provider ?? "openai_compat");
  const [label, setLabel] = useState(replace?.label ?? "");
  const [baseUrl, setBaseUrl] = useState(replace?.base_url ?? "");
  const [key, setKey] = useState("");
  const [model, setModel] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [failed, setFailed] = useState<AiTestResult | null>(null);

  const submit = async (saveAnyway = false) => {
    setBusy(true);
    setErr(null);
    setFailed(null);
    const body: Record<string, unknown> = { label, base_url: baseUrl, reason, test_model_id: model, save_anyway: saveAnyway };
    if (key) body.api_key = key;
    try {
      if (replace) await updateAiCredential(replace.id, body);
      else await createAiCredential({ ...body, provider });
      setKey("");
      onDone();
    } catch (e) {
      const test = e instanceof ApiError ? (e.data as { errors?: { test?: AiTestResult } })?.errors?.test : undefined;
      if (test) setFailed(test);
      else setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="space-y-3 rounded-lg border p-4" onSubmit={(e) => { e.preventDefault(); void submit(false); }}>
      <h4 className="font-medium">
        {replace ? (isAr ? `استبدال مفتاح: ${replace.label}` : `Replace key: ${replace.label}`) : (isAr ? "إضافة مزوّد" : "Add a provider")}
      </h4>
      <div className="grid gap-2 sm:grid-cols-2">
        {!replace && (
          <select aria-label={isAr ? "المزوّد" : "Provider"} className={select} value={provider} onChange={(e) => setProvider(e.target.value)}>
            {cfg.providers.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
          </select>
        )}
        <Input aria-label={isAr ? "الاسم" : "Label"} placeholder={isAr ? "اسم للتعريف" : "Label"} value={label} onChange={(e) => setLabel(e.target.value)} />
        {(provider === "openai_compat" || provider === "anthropic" || provider === "google") && (
          <Input aria-label={isAr ? "الرابط الأساسي" : "Base URL"} placeholder="https://…/v1" dir="ltr" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} />
        )}
        {provider !== "bedrock" && (
          <Input
            aria-label={isAr ? "مفتاح الـAPI" : "API key"} type="password" autoComplete="new-password" dir="ltr"
            placeholder={replace ? (isAr ? `الحالي ينتهي بـ ${replace.key_last4}. اكتب الجديد` : `Current ends in ${replace.key_last4}. Type the new one`) : "sk-…"}
            value={key} onChange={(e) => setKey(e.target.value)}
          />
        )}
        <Input aria-label={isAr ? "نموذج للاختبار" : "Model for the test"} placeholder={isAr ? "نموذج للاختبار" : "Model id to test with"} dir="ltr" value={model} onChange={(e) => setModel(e.target.value)} />
        <Input aria-label={isAr ? "السبب" : "Reason"} placeholder={isAr ? "السبب (يُسجَّل)" : "Reason (audited)"} value={reason} onChange={(e) => setReason(e.target.value)} />
      </div>
      {provider === "bedrock" && (
        <p className="text-xs text-muted-foreground">
          {isAr ? "Bedrock يستخدم صلاحيات السيرفر (IAM). لا حاجة لمفتاح." : "Bedrock uses the server's own AWS access (IAM). No key needed."}
        </p>
      )}
      {failed && (
        <div role="alert" className="space-y-2 rounded-md border border-destructive/40 p-3">
          <TestResult r={failed} />
          <p className="text-sm">{isAr ? "لم يُحفظ المفتاح. يمكنك الحفظ رغم فشل الاختبار." : "The key was not saved. You can still save it."}</p>
          <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => void submit(true)}>
            {isAr ? "احفظ رغم الفشل" : "Save anyway"}
          </Button>
        </div>
      )}
      {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
      <div className="flex gap-2">
        <Button type="submit" disabled={busy || reason.trim().length < 3 || !label.trim()}>
          {isAr ? "اختبار وحفظ" : "Test and save"}
        </Button>
        <Button type="button" variant="outline" onClick={onDone}>{isAr ? "إلغاء" : "Cancel"}</Button>
      </div>
    </form>
  );
}

function RouteRow({ cfg, task, refresh }: { cfg: AiConfig; task: { key: string; label: string }; refresh: () => void }) {
  const isAr = useIsAr();
  const active = cfg.routes.find((r) => r.task === task.key && r.is_active);
  const [cred, setCred] = useState<string>(String(active?.credential_id ?? cfg.credentials[0]?.id ?? ""));
  const [model, setModel] = useState(active?.model_id ?? "");
  const [fallback, setFallback] = useState<string>(String(active?.fallback_route_id ?? ""));
  const [maxTokens, setMaxTokens] = useState<string>(active?.max_tokens ? String(active.max_tokens) : "");
  const [timeout, setTimeoutS] = useState<string>(String(active?.timeout_s ?? 30));
  const [retries, setRetries] = useState<string>(String(active?.retries ?? 1));
  const [cin, setCin] = useState<string>(active?.cost_in_per_1k ?? "0");
  const [cout, setCout] = useState<string>(active?.cost_out_per_1k ?? "0");
  const [ask, setAsk] = useState<null | "save" | "remove">(null);

  return (
    <tr className="border-t align-top">
      <td className="p-2 font-medium">{task.label}</td>
      <td className="p-2">
        <select aria-label={`${task.key} provider`} className={select} value={cred} onChange={(e) => setCred(e.target.value)}>
          {cfg.credentials.map((c) => <option key={c.id} value={c.id}>{c.label} ({c.provider})</option>)}
        </select>
      </td>
      <td className="p-2"><Input aria-label={`${task.key} model`} dir="ltr" className="h-9 w-48" value={model} onChange={(e) => setModel(e.target.value)} /></td>
      <td className="p-2">
        <select aria-label={`${task.key} fallback`} className={select} value={fallback} onChange={(e) => setFallback(e.target.value)}>
          <option value="">{isAr ? "بدون" : "none"}</option>
          {cfg.routes.filter((r) => r.id !== active?.id).map((r) => <option key={r.id} value={r.id}>{r.task}: {r.model_id}</option>)}
        </select>
      </td>
      <td className="p-2">
        <div className="grid grid-cols-2 gap-1 text-xs">
          <Input aria-label={`${task.key} max tokens`} placeholder={isAr ? "الحد الأقصى للرموز" : "max tokens"} className="h-8" value={maxTokens} onChange={(e) => setMaxTokens(e.target.value)} />
          <Input aria-label={`${task.key} timeout`} placeholder={isAr ? "المهلة بالثواني" : "timeout s"} className="h-8" value={timeout} onChange={(e) => setTimeoutS(e.target.value)} />
          <Input aria-label={`${task.key} retries`} placeholder={isAr ? "عدد المحاولات" : "retries"} className="h-8" value={retries} onChange={(e) => setRetries(e.target.value)} />
          <Input aria-label={`${task.key} price in`} placeholder="$/1k in" className="h-8" value={cin} onChange={(e) => setCin(e.target.value)} />
          <Input aria-label={`${task.key} price out`} placeholder={isAr ? "$ لكل 1000 رمز ناتج" : "$/1k out"} className="h-8" value={cout} onChange={(e) => setCout(e.target.value)} />
        </div>
      </td>
      <td className="p-2">
        <div className="flex flex-col gap-1">
          <Button size="sm" disabled={!cred || !model.trim()} onClick={() => setAsk("save")}>{active ? (isAr ? "تحديث" : "Update") : (isAr ? "تفعيل" : "Activate")}</Button>
          {active && <Button size="sm" variant="outline" onClick={() => setAsk("remove")}>{isAr ? "إزالة" : "Remove"}</Button>}
        </div>
        <ReasonDialog
          open={ask !== null}
          title={ask === "remove" ? (isAr ? "إزالة المسار" : "Remove route") : (isAr ? "حفظ المسار" : "Save route")}
          confirmLabel={isAr ? "تأكيد" : "Confirm"}
          onClose={() => setAsk(null)}
          onConfirm={async (reason) => {
            if (ask === "remove" && active) await deleteAiRoute(active.id, reason);
            else {
              await saveAiRoute(active?.id ?? null, {
                task: task.key, credential_id: Number(cred), model_id: model.trim(), is_active: true, reason,
                fallback_route_id: fallback ? Number(fallback) : null,
                max_tokens: maxTokens ? Number(maxTokens) : null, timeout_s: Number(timeout) || 30,
                retries: Number(retries) || 0, cost_in_per_1k: cin || "0", cost_out_per_1k: cout || "0",
              });
            }
            refresh();
          }}
        />
      </td>
    </tr>
  );
}

const AREA_LABELS: Record<string, { en: string; ar: string }> = {
  rashid: { en: "Rashid", ar: "راشد" },
  cv_tailor: { en: "CV tailor", ar: "تحسين السيرة الذاتية" },
  cover_letters: { en: "Cover letters", ar: "خطابات التقديم" },
  interviews: { en: "Interviews", ar: "المقابلات" },
  job_summary: { en: "Job summary", ar: "ملخص الوظيفة" },
  admin_agent: { en: "Admin agent", ar: "المساعد الإداري" },
  other: { en: "Other", ar: "أخرى" },
};
const money = (v: string) => `$${Number(v || 0).toFixed(4)}`;

/** Cost and calls per task route and per product area, for the last 1, 7 or 30 days (from AIUsage rows). */
function UsageBreakdown({ cfg }: { cfg: AiConfig }) {
  const isAr = useIsAr();
  const [days, setDays] = useState(7);
  const q = useQuery({ queryKey: ["admin", "ai-usage", days], queryFn: () => getAiUsage(days) });
  const taskLabel = (k: string) => cfg.tasks.find((t) => t.key === k)?.label ?? (k || (isAr ? "غير محدد" : "unset"));
  const table = (
    title: string, rows: { key: string; label: string; calls: number; cost_usd: string; errors: number }[], testId: string,
  ) => (
    <div className="space-y-1" data-testid={testId}>
      <h4 className="text-sm font-medium">{title}</h4>
      <table className="w-full text-sm">
        <thead>
          <tr className="text-muted-foreground">
            {[isAr ? "البند" : "Item", isAr ? "الطلبات" : "Calls", isAr ? "التكلفة" : "Cost", isAr ? "الأخطاء" : "Errors"].map((h) => (
              <th key={h} className="p-2 text-start">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key} className="border-t">
              <td className="p-2">{r.label}</td><td className="p-2">{r.calls}</td>
              <td className="p-2" dir="ltr">{money(r.cost_usd)}</td><td className="p-2">{r.errors}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
  return (
    <div className="space-y-3 rounded-lg border p-4" data-testid="ai-usage-breakdown">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">{isAr ? "الاستخدام والتكلفة" : "Usage and cost"}</h3>
        <div role="group" aria-label={isAr ? "الفترة" : "Period"} className="flex gap-1">
          {[1, 7, 30].map((d) => (
            <Button key={d} size="sm" variant={d === days ? "default" : "outline"} aria-pressed={d === days} onClick={() => setDays(d)}>
              {d === 1 ? (isAr ? "يوم" : "1 day") : isAr ? `${d} يومًا` : `${d} days`}
            </Button>
          ))}
        </div>
      </div>
      <StateBox loading={q.isLoading} error={q.error}>
        {q.data && (
          <div className="grid gap-4 lg:grid-cols-2">
            {table(isAr ? "حسب المجال" : "By product area", (q.data.by_area ?? []).map((a) => ({
              key: a.area, label: isAr ? AREA_LABELS[a.area]?.ar ?? a.area : AREA_LABELS[a.area]?.en ?? a.area,
              calls: a.calls, cost_usd: a.cost_usd, errors: a.errors,
            })), "usage-by-area")}
            {table(isAr ? "حسب مسار المهمة" : "By task route", (q.data.by_task ?? []).map((t) => ({
              key: t.task || "unset", label: taskLabel(t.task), calls: t.calls, cost_usd: t.cost_usd, errors: t.errors,
            })), "usage-by-task")}
            {(q.data.by_staff?.length ?? 0) > 0 && (
              <p className="text-xs text-muted-foreground lg:col-span-2">
                {isAr ? "عمل الموظفين عبر المساعد الإداري" : "Staff work through the admin agent"}:{" "}
                {q.data.by_staff!.map((s) => `#${s.staff_id} ${s.calls} · ${money(s.cost_usd)}`).join(", ")}
              </p>
            )}
          </div>
        )}
      </StateBox>
    </div>
  );
}

/** Live check of every task route: one row per task with the provider, model, latency and result. */
function RouteTests({ cfg }: { cfg: AiConfig }) {
  const isAr = useIsAr();
  const [busy, setBusy] = useState(false);
  const [rows, setRows] = useState<AiRouteTestResult[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const run = async () => {
    setBusy(true);
    setErr(null);
    try {
      setRows((await testAiRoutes()).results);
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  const taskLabel = (k: string) => cfg.tasks.find((t) => t.key === k)?.label ?? k;
  return (
    <div className="space-y-2" data-testid="route-tests">
      <div className="flex flex-wrap items-center gap-3">
        <Button size="sm" variant="outline" disabled={busy || !cfg.routes.some((r) => r.is_active)} onClick={() => void run()}>
          {busy ? (isAr ? "جارٍ الاختبار…" : "Testing…") : (isAr ? "اختبار كل المسارات" : "Test every task route")}
        </Button>
        <span className="text-xs text-muted-foreground">
          {isAr ? "يرسل طلبًا صغيرًا حقيقيًا لكل مهمة ويعرض زمن الاستجابة والنتيجة." : "Sends one small real call per task and shows the latency and result."}
        </span>
      </div>
      {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
      {rows && (
        <ul className="space-y-1 text-sm" role="status">
          {rows.length === 0 && <li className="text-muted-foreground">{isAr ? "لا مسارات فعّالة." : "No active routes."}</li>}
          {rows.map((r) => (
            <li key={r.route_id} className={r.ok === false ? "text-destructive" : r.ok ? "text-success" : "text-muted-foreground"}>
              <strong>{taskLabel(r.task)}</strong> · {r.provider} · {r.model} ·{" "}
              {r.ok === null ? (isAr ? "لا يمكن اختباره هنا" : "not testable here") : r.ok ? (isAr ? "يعمل" : "works") : (isAr ? "فشل" : "failed")}
              {r.ok !== null && ` · ${r.latency_ms} ms`}
              {r.fallback && ` · ${isAr ? "احتياطي" : "fallback"}: ${r.fallback}`}
              {r.error ? ` · ${r.error}` : ""}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function AiConfigModule() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "ai-config"], queryFn: getAiConfig });
  const usage = useQuery({ queryKey: ["admin", "ai-usage"], queryFn: () => getAiUsage(30) });
  const [form, setForm] = useState<null | { replace: AiCredential | null }>(null);
  const [toggle, setToggle] = useState<boolean | null>(null);
  const [del, setDel] = useState<AiCredential | null>(null);
  const [tester, setTester] = useState<{ id: number; model: string; busy: boolean; result?: AiTestResult; error?: string } | null>(null);
  const [bScope, setBScope] = useState("global");
  const [bFeature, setBFeature] = useState("");
  const [bLimit, setBLimit] = useState("");
  const [bDaily, setBDaily] = useState("");
  const [bAsk, setBAsk] = useState(false);
  const [bDel, setBDel] = useState<number | null>(null);
  const cfg = q.data;
  const refresh = () => { qc.invalidateQueries({ queryKey: ["admin", "ai-config"] }); qc.invalidateQueries({ queryKey: ["admin", "ai-usage"] }); };

  const runTest = async (c: AiCredential) => {
    if (!tester?.model.trim()) return;
    setTester({ ...tester, busy: true, result: undefined, error: undefined });
    try {
      const result = await testAiCredential({ credential_id: c.id, model_id: tester.model.trim() });
      setTester({ id: c.id, model: tester.model, busy: false, result });
    } catch (e) {
      setTester({ id: c.id, model: tester.model, busy: false, error: errorText(e) });
    }
  };

  return (
    <section aria-labelledby="ai-h" className="space-y-8">
      <div className="flex items-center gap-2">
        <KeyRound className="h-5 w-5" />
        <h2 id="ai-h" className="text-lg font-semibold">{isAr ? "موديل الذكاء الاصطناعي ومفتاح الـAPI" : "AI Model & API Key"}</h2>
      </div>
      <StateBox loading={q.isLoading} error={q.error}>
        {cfg && (
          <>
            <div className="rounded-lg border p-4 space-y-2">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <p className="font-medium">{isAr ? "بوابة الذكاء الاصطناعي" : "AI gateway"}</p>
                  <p className="text-sm text-muted-foreground">
                    {cfg.key_source.gateway_enabled
                      ? (isAr ? "مفعّلة: المسارات أدناه هي التي تعمل." : "On: the routes below serve each task.")
                      : (isAr ? "متوقفة: الذكاء الاصطناعي يعمل عبر Bedrock بصلاحيات السيرفر كما كان." : "Off: AI runs through Bedrock with the server's own access, as before.")}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {isAr ? "مصدر المفتاح الاحتياطي" : "Fallback key source"}: {cfg.key_source.legacy_source} ({cfg.key_source.legacy_credentials})
                  </p>
                </div>
                <Switch aria-label={isAr ? "مفتاح البوابة" : "gateway switch"} checked={cfg.key_source.gateway_enabled} onCheckedChange={(on) => setToggle(on)} />
              </div>
            </div>

            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold">{isAr ? "المزوّدون والمفاتيح" : "Providers and keys"}</h3>
                {!form && <Button size="sm" onClick={() => setForm({ replace: null })}>{isAr ? "إضافة مزوّد" : "Add a provider"}</Button>}
              </div>
              {form && <CredentialForm cfg={cfg} replace={form.replace} onDone={() => { setForm(null); refresh(); }} />}
              {cfg.credentials.length === 0 && !form && <p className="text-sm text-muted-foreground">{isAr ? "لا مزوّدين بعد." : "No providers yet."}</p>}
              <ul className="space-y-2">
                {cfg.credentials.map((c) => (
                  <li key={c.id} className="rounded-lg border p-3 space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{c.label}</span>
                      <Badge variant="outline">{c.provider}</Badge>
                      <Badge variant="outline">{c.has_key ? `…${c.key_last4}` : (isAr ? "بدون مفتاح" : "no key")}</Badge>
                      {!c.is_active && <Badge variant="destructive">{isAr ? "معطّل" : "inactive"}</Badge>}
                      <span className="text-xs text-muted-foreground">{isAr ? "آخر تغيير" : "rotated"} {when(c.rotated_at)}</span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Input aria-label={`${c.label} test model`} dir="ltr" className="h-8 w-52" placeholder={isAr ? "نموذج للاختبار" : "model id"}
                        value={tester?.id === c.id ? tester.model : ""} onChange={(e) => setTester({ id: c.id, model: e.target.value, busy: false })} />
                      <Button size="sm" variant="outline" disabled={tester?.id !== c.id || !tester.model.trim() || tester.busy} onClick={() => void runTest(c)}>
                        {isAr ? "اختبار الاتصال" : "Test connection"}
                      </Button>
                      <Button size="sm" variant="outline" onClick={() => setForm({ replace: c })}>{isAr ? "استبدال المفتاح" : "Replace key"}</Button>
                      <Button size="sm" variant="ghost" onClick={() => setDel(c)}>{isAr ? "حذف" : "Delete"}</Button>
                    </div>
                    {tester?.id === c.id && tester.result && <TestResult r={tester.result} />}
                    {tester?.id === c.id && tester.error && <p role="alert" className="text-sm text-destructive">{tester.error}</p>}
                  </li>
                ))}
              </ul>
            </div>

            {cfg.credentials.length > 0 && (
              <div className="space-y-3 overflow-x-auto">
                <h3 className="font-semibold">{isAr ? "النموذج لكل مهمة" : "Model per task"}</h3>
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-muted-foreground">
                      {["Task", "Provider", "Model", "Fallback", "Limits and prices", ""].map((h, i) => <th key={i} className="p-2 text-start">{h}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {cfg.tasks.map((t) => <RouteRow key={`${t.key}-${cfg.routes.map((r) => r.id + r.model_id).join()}`} cfg={cfg} task={t} refresh={refresh} />)}
                  </tbody>
                </table>
                <RouteTests cfg={cfg} />
                <p className="text-xs text-muted-foreground">
                  {isAr
                    ? "يعمل النص (chat, fast, reasoning) والتضمينات والصوت عبر البوابة، ويتبع راشد والمساعد الإداري المسار الذي تحدده هنا دون إعادة نشر. الرؤية تُحفظ هنا وتُربط لاحقًا."
                    : "Text (chat, fast, reasoning), embeddings and voice run through the gateway. Rashid and the admin agent follow the route you set here with no redeploy. Vision is stored here and wired later."}
                </p>
              </div>
            )}

            <div className="space-y-3">
              <h3 className="font-semibold">{isAr ? "الميزانيات الشهرية" : "Monthly budgets"}</h3>
              <ul className="space-y-1 text-sm">
                {cfg.budgets.map((b) => (
                  <li key={b.id} className="flex flex-wrap items-center gap-2">
                    <Badge variant="outline">{b.scope === "global" ? (isAr ? "عام" : "global") : b.feature_key}</Badge>
                    ${b.monthly_limit_usd} · {isAr ? "مصروف" : "spent"} ${b.spent_usd} · {isAr ? "متبقٍ" : "left"} ${b.remaining_usd}
                    {b.daily_limit_usd && (
                      <span data-testid={`budget-daily-${b.id}`}>
                        · {isAr ? "يوميًا" : "daily"} ${b.daily_limit_usd} ({isAr ? "اليوم" : "today"} ${b.spent_today_usd ?? "0"})
                      </span>
                    )}
                    {b.hard_stop && <Badge>{isAr ? "إيقاف صارم" : "hard stop"}</Badge>}
                    <Button size="sm" variant="ghost" onClick={() => setBDel(b.id)}>{isAr ? "إزالة" : "Remove"}</Button>
                  </li>
                ))}
              </ul>
              <div className="flex flex-wrap items-end gap-2">
                <select aria-label={isAr ? "نطاق الميزانية" : "budget scope"} className={select} value={bScope} onChange={(e) => setBScope(e.target.value)}>
                  <option value="global">{isAr ? "عام" : "Global"}</option>
                  <option value="feature">{isAr ? "ميزة" : "One feature"}</option>
                </select>
                {bScope === "feature" && <Input aria-label={isAr ? "مفتاح الميزة" : "feature key"} className="h-9 w-40" placeholder="cv_parsing" value={bFeature} onChange={(e) => setBFeature(e.target.value)} />}
                <Input aria-label={isAr ? "الحد الشهري" : "monthly limit"} className="h-9 w-32" placeholder={isAr ? "دولار / شهرياً" : "USD / month"} value={bLimit} onChange={(e) => setBLimit(e.target.value)} />
                <Input aria-label={isAr ? "الحد اليومي" : "daily limit"} className="h-9 w-32" placeholder={isAr ? "دولار / يوم (اختياري)" : "USD / day (optional)"} value={bDaily} onChange={(e) => setBDaily(e.target.value)} />
                <Button size="sm" disabled={!bLimit.trim() || (bScope === "feature" && !bFeature.trim())} onClick={() => setBAsk(true)}>
                  {isAr ? "حفظ الميزانية" : "Save budget"}
                </Button>
              </div>
              <p className="text-xs text-muted-foreground">
                {isAr ? "عند بلوغ الميزانية يتوقف الذكاء الاصطناعي لهذه الميزة فوراً ويصلك تنبيه." : "When a budget is used up, AI stops for that scope at once and an alert is raised."}
              </p>
            </div>
          </>
        )}
      </StateBox>

      <div className="space-y-3">
        <h3 className="font-semibold">{isAr ? "الاستخدام وحالة الميزات (آخر 30 يوماً)" : "Usage and feature status (last 30 days)"}</h3>
        {usage.data?.credits && (
          <div className="rounded-lg border p-3 text-sm space-y-2" data-testid="ai-credits-panel">
            <p className="font-medium">{isAr ? "رصيد الذكاء الاصطناعي (ai_credits)" : "AI credits (ai_credits)"}</p>
            <p className="text-muted-foreground">
              {usage.data.credits.enforced
                ? (isAr ? "الخصم مفعّل: كل استدعاء ناجح يستهلك رصيداً." : "Charging is on: each successful call uses credits.")
                : (isAr ? "الخصم متوقف: لا يُرفض ولا يُخصم أي استدعاء." : "Charging is off: no call is refused or charged.")}
            </p>
            {!usage.data.credits.configured ? (
              <p>{isAr ? "لم يُضبط كتالوج الرصيد بعد." : "The credits catalogue is not set up yet."}</p>
            ) : (
              <>
                <p>{isAr ? "المستهلك هذه الفترة" : "Used this period"}: {usage.data.credits.total_used}</p>
                {usage.data.credits.top.length > 0 && (
                  <table className="w-full">
                    <thead><tr className="text-muted-foreground">{[isAr ? "الجهة" : "Account", isAr ? "المستهلك" : "Used"].map((h) => <th key={h} className="p-2 text-start">{h}</th>)}</tr></thead>
                    <tbody>
                      {usage.data.credits.top.map((t) => (
                        <tr key={`${t.subject_type}:${t.subject_id}`} className="border-t"><td className="p-2">{t.subject_type} #{t.subject_id}</td><td className="p-2">{t.used}</td></tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </>
            )}
          </div>
        )}
        {cfg && <UsageBreakdown cfg={cfg} />}
        <StateBox loading={usage.isLoading} error={usage.error} empty={(usage.data?.status.length ?? 0) === 0 && (usage.data?.by_feature.length ?? 0) === 0}
          emptyText={isAr ? "لا استخدام مسجّل بعد." : "No AI calls recorded yet."}>
          {usage.data && (
            <>
              <p className="text-sm">{isAr ? "إنفاق هذا الشهر" : "This month"}: ${usage.data.month_spend_usd}</p>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {usage.data.status.map((s) => (
                  <div key={s.feature} className="rounded-lg border p-3 text-sm space-y-1">
                    <p className="font-medium">{s.feature}</p>
                    <p>{s.provider} · {s.model || "—"}</p>
                    <p className="text-muted-foreground">
                      {isAr ? "آخر نجاح" : "last success"} {when(s.last_success)} · 24h: {s.calls_24h} {isAr ? "طلب" : "calls"}
                      {s.error_rate_24h !== null && ` · ${Math.round(s.error_rate_24h * 100)}% ${isAr ? "أخطاء" : "errors"}`}
                    </p>
                    {s.enabled === false && <Badge variant="destructive">{isAr ? "الميزة موقوفة" : "feature switched off"}</Badge>}
                  </div>
                ))}
              </div>
              <table className="w-full text-sm">
                <thead><tr className="text-muted-foreground">{["Feature", "Calls", "Tokens in", "Tokens out", "Cost USD", "Errors"].map((h) => <th key={h} className="p-2 text-start">{h}</th>)}</tr></thead>
                <tbody>
                  {usage.data.by_feature.map((f) => (
                    <tr key={f.feature} className="border-t"><td className="p-2">{f.feature}</td><td className="p-2">{f.calls}</td><td className="p-2">{f.tokens_in}</td><td className="p-2">{f.tokens_out}</td><td className="p-2">{f.cost_usd}</td><td className="p-2">{f.errors}</td></tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </StateBox>
      </div>

      <ReasonDialog open={toggle !== null} title={toggle ? (isAr ? "تفعيل البوابة" : "Turn the gateway on") : (isAr ? "إيقاف البوابة" : "Turn the gateway off")}
        confirmLabel={isAr ? "تأكيد" : "Confirm"} onClose={() => setToggle(null)}
        onConfirm={async (reason) => { await setAiEnabled(toggle === true, reason); refresh(); }} />
      <ReasonDialog open={del !== null} title={isAr ? "حذف المزوّد" : "Delete provider"} confirmLabel={isAr ? "حذف" : "Delete"}
        onClose={() => setDel(null)} onConfirm={async (reason) => { if (del) await deleteAiCredential(del.id, reason); refresh(); }} />
      <ReasonDialog open={bAsk} title={isAr ? "حفظ الميزانية" : "Save budget"} confirmLabel={isAr ? "حفظ" : "Save"} onClose={() => setBAsk(false)}
        onConfirm={async (reason) => {
          await saveAiBudget({ scope: bScope, feature_key: bScope === "feature" ? bFeature.trim() : "", monthly_limit_usd: bLimit.trim(), daily_limit_usd: bDaily.trim(), hard_stop: true, reason });
          setBLimit(""); refresh();
        }} />
      <ReasonDialog open={bDel !== null} title={isAr ? "إزالة الميزانية" : "Remove budget"} confirmLabel={isAr ? "إزالة" : "Remove"} onClose={() => setBDel(null)}
        onConfirm={async (reason) => { if (bDel !== null) await deleteAiBudget(bDel, reason); refresh(); }} />
    </section>
  );
}

import { Suspense, lazy, useEffect, useMemo, useState } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";
import { useQueries, useQuery } from "@tanstack/react-query";
import {
  Activity, BarChart3, Bell, Bot, Briefcase, Building2, ChevronLeft, ChevronRight, ClipboardCheck, CreditCard,
  Database, FileText, Image, KeyRound, Languages, LayoutGrid, Link2, Moon, Search, ShieldCheck, ToggleLeft, Upload,
  TrendingUp, UserCheck, Users, type LucideIcon,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList,
} from "@/components/ui/command";
import { useTheme } from "@/hooks/use-theme";
import { getAdminMe, notificationSummary } from "@/services/adminPlane";
import { apiRequest } from "@/services/client";
import { MODULES, visibleModules, type Health } from "./moduleRegistry";
import { StateBox, word } from "./modules/common";
import CopilotDock from "./modules/CopilotDock";
import { ConnectionBanner, useConnection, useConsolePreferences } from "./consoleState";
import type { ThemeChoice } from "@/services/adminPreferences";
import { initialSidebarCollapsed } from "./sidebarState";

const SIDEBAR_KEY = "admin-console-collapsed";

/** Icon per module id for the collapsed sidebar; modules without one get the generic grid icon. */
const ICONS: Record<string, LucideIcon> = {
  users: Users, companies: Building2, candidates: UserCheck, approvals: ClipboardCheck, notifications: Bell,
  "system-health": Activity, switches: ToggleLeft, roles: ShieldCheck, ai: KeyRound, "rashid-kb": Bot,
  "rashid-rules": Bot, pricing: CreditCard, exports: Upload, analytics: BarChart3, sources: Database,
  cms: FileText, jobs: Briefcase, media: Image, audit: ShieldCheck, redirects: Link2, "search-trends": TrendingUp,
  "rashid-usage": Bot, "notification-center": Bell, "settings-hub": ToggleLeft, "companies-legacy": Building2, "packages-legacy": CreditCard,
};

/** Admin console shell (spec 01 task 5): sidebar, Ctrl/Cmd+K palette, environment badge, alerts, approvals. */
export default function AdminConsole() {
  const { module } = useParams();
  const navigate = useNavigate();
  const { lang, toggleLang } = useTheme();
  const isAr = lang === "ar";
  const [collapsed, setCollapsed] = useState(() => initialSidebarCollapsed(localStorage.getItem(SIDEBAR_KEY), window.innerWidth));
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [term, setTerm] = useState("");
  const { choice, chooseTheme, save } = useConsolePreferences(setCollapsed);
  const conn = useConnection();

  const me = useQuery({ queryKey: ["admin", "me"], queryFn: getAdminMe });
  const summary = useQuery({
    queryKey: ["admin", "summary"], queryFn: notificationSummary, refetchInterval: 30000,
    enabled: !!me.data?.permissions.includes("system.health"),
  });

  const allowed = useMemo(
    () => MODULES.filter((m) => me.data?.permissions.includes(m.permission) && (!m.flag || me.data.flags[m.flag] !== false)),
    [me.data],
  );
  const probes = useQueries({
    queries: allowed.map((m) => ({
      queryKey: ["admin", "health", m.id],
      queryFn: async () => { await apiRequest(m.healthPath ?? "/admin-api/me/"); return true; },
      retry: false,
      staleTime: 60000,
    })),
  });
  const health: Record<string, Health> = {};
  allowed.forEach((m, i) => {
    const p = probes[i];
    health[m.id] = p.isError ? "down" : p.isSuccess ? "ok" : "unknown";
  });
  const { visible, hidden } = visibleModules(MODULES, me.data ?? null, health);
  const unavailable = hidden.filter((h) => h.reason === "unhealthy").length;

  useEffect(() => localStorage.setItem(SIDEBAR_KEY, collapsed ? "1" : "0"), [collapsed]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const canSearchUsers = !!me.data?.permissions.includes("users.view");
  const hits = useQuery({
    queryKey: ["admin", "palette", term],
    enabled: paletteOpen && canSearchUsers && term.trim().length >= 2,
    queryFn: async () => {
      const d = await apiRequest<{ results?: { type: string; id: number; label: string; detail: string }[] } | { type: string; id: number; label: string; detail: string }[]>(
        "/admin-api/search/", { params: { q: term.trim(), limit: 8 } });
      const list = Array.isArray(d) ? d : d?.results ?? [];
      return list.filter((r) => r.type === "user");
    },
  });

  const active = visible.find((m) => m.id === module) ?? null;
  const Body = useMemo(() => (active ? lazy(active.load) : null), [active]);

  if (me.isLoading) return <div className="p-8"><StateBox loading error={null}><></></StateBox></div>;
  if (me.error) return <div className="p-8"><StateBox loading={false} error={me.error}><></></StateBox></div>;
  // The home screen (Overview with the live tiles) is the landing page when the staff member may open it.
  const landing = visible.find((m) => m.id === "overview") ?? visible[0];
  if (!module && landing) return <Navigate to={`/admin/console/${landing.id}`} replace />;

  const envClass = me.data?.environment === "production" ? "bg-destructive text-destructive-foreground" : "bg-warning text-signal-foreground";

  return (
    <div className="flex min-h-screen bg-background text-foreground" dir={isAr ? "rtl" : "ltr"}>
      <nav aria-label={isAr ? "وحدات الإدارة" : "Admin modules"}
        className={`border-e bg-card transition-[width] duration-sidebar ${collapsed ? "w-14" : "w-60"} shrink-0`}>
        <div className="flex items-center justify-between p-3">
          {!collapsed && <span className="font-semibold">{isAr ? "لوحة الإدارة" : "Admin console"}</span>}
          <Button size="icon" variant="ghost" aria-label={collapsed ? (isAr ? "توسيع القائمة" : "Expand") : (isAr ? "طي القائمة" : "Collapse")} onClick={() => { setCollapsed(!collapsed); save({ sidebar_collapsed: !collapsed }); }}>
            {collapsed ? <ChevronRight className="h-4 w-4 rtl:rotate-180" /> : <ChevronLeft className="h-4 w-4 rtl:rotate-180" />}
          </Button>
        </div>
        <ul className="space-y-1 p-2">
          {visible.map((m) => (
            <li key={m.id}>
              <Link to={`/admin/console/${m.id}`} aria-current={m.id === module ? "page" : undefined}
                title={isAr ? m.labelAr : m.labelEn}
                className={`flex items-center gap-2 rounded-md px-3 py-2 text-sm hover:bg-muted ${m.id === module ? "bg-muted font-medium" : ""}`}>
                {collapsed ? (() => { const Icon = ICONS[m.id] ?? LayoutGrid; return <Icon className="h-4 w-4 mx-auto" aria-hidden="true" />; })() : null}
                <span className={collapsed ? "sr-only" : ""}>{isAr ? m.labelAr : m.labelEn}</span>
              </Link>
            </li>
          ))}
        </ul>
        {!collapsed && (
          <div className="p-3 space-y-2 text-xs text-muted-foreground">
            {unavailable > 0 && <p role="status">{isAr ? `${unavailable} وحدة غير متاحة حالياً` : `${unavailable} module(s) unavailable right now`}</p>}
            <Link className="underline" to="/admin">{isAr ? "لوحة الإدارة القديمة" : "Classic admin dashboard"}</Link>
          </div>
        )}
      </nav>

      <div className="flex-1 min-w-0">
        <header className="flex flex-wrap items-center gap-2 border-b p-3">
          <Button variant="outline" size="sm" onClick={() => setPaletteOpen(true)} className="gap-2">
            <Search className="h-4 w-4" /> {isAr ? "بحث" : "Search"} <kbd className="text-xs text-muted-foreground">Ctrl K</kbd>
          </Button>
          <div className="ms-auto flex items-center gap-2">
            <Badge className={envClass} aria-label={isAr ? "البيئة" : "Environment"}>{word(me.data?.environment, isAr)}</Badge>
            {me.data?.permissions.includes("approvals.decide") && (
              <Button size="sm" variant="ghost" onClick={() => navigate("/admin/console/approvals")} aria-label={isAr ? "الموافقات" : "Approvals"}>
                <ClipboardCheck className="h-4 w-4" />
                {!!summary.data?.pending_approvals && <Badge className="ms-1">{summary.data.pending_approvals}</Badge>}
              </Button>
            )}
            {me.data?.permissions.includes("system.health") && (
              <Button size="sm" variant="ghost" onClick={() => navigate("/admin/console/notifications")} aria-label={isAr ? "التنبيهات" : "Alerts"}>
                <Bell className="h-4 w-4" />
                {!!summary.data?.open && <Badge className="ms-1" variant="destructive">{summary.data.open}</Badge>}
              </Button>
            )}
            <label className="flex items-center gap-1 text-xs">
              <Moon className="h-4 w-4" aria-hidden="true" />
              <select aria-label={isAr ? "السمة" : "Theme"} value={choice}
                className="rounded-md border bg-background px-1 py-1 text-xs"
                onChange={(e) => chooseTheme(e.target.value as ThemeChoice)}>
                <option value="light">{isAr ? "فاتح" : "Light"}</option>
                <option value="dark">{isAr ? "داكن" : "Dark"}</option>
                <option value="night">{isAr ? "ليلي" : "Night"}</option>
                <option value="system">{isAr ? "حسب الجهاز" : "System"}</option>
              </select>
            </label>
            <Button size="icon" variant="ghost" aria-label={isAr ? "اللغة" : "Language"}
              onClick={() => { toggleLang(); save({ language: isAr ? "en" : "ar" }); }}><Languages className="h-4 w-4" /></Button>
          </div>
        </header>
        {conn.down && <ConnectionBanner isAr={isAr} checking={conn.checking} onRetry={conn.retry} />}
        <main className="p-4 lg:p-6 overflow-x-auto">
          {active && Body ? (
            <Suspense fallback={<StateBox loading error={null}><></></StateBox>}>
              <Body />
            </Suspense>
          ) : (
            <p role="alert" className="text-sm">
              {isAr ? "هذه الوحدة غير متاحة لك أو متوقفة حالياً." : "This module is not available to you or is switched off right now."}
            </p>
          )}
        </main>
      </div>
      {module !== "copilot" && me.data?.permissions.includes("admin.copilot") && me.data.flags["admin_agent"] === true && (
        <CopilotDock moduleId={module} />
      )}

      <CommandDialog open={paletteOpen} onOpenChange={setPaletteOpen}>
        <CommandInput placeholder={isAr ? "اذهب إلى وحدة أو ابحث عن مستخدم…" : "Go to a module or find a user…"} value={term} onValueChange={setTerm} />
        <CommandList>
          <CommandEmpty>{isAr ? "لا نتائج." : "No results."}</CommandEmpty>
          <CommandGroup heading={isAr ? "الوحدات" : "Modules"}>
            {visible.map((m) => (
              <CommandItem key={m.id} onSelect={() => { setPaletteOpen(false); navigate(`/admin/console/${m.id}`); }}>
                {isAr ? m.labelAr : m.labelEn}
              </CommandItem>
            ))}
          </CommandGroup>
          {(hits.data?.length ?? 0) > 0 && (
            <CommandGroup heading={isAr ? "المستخدمون" : "Users"}>
              {hits.data!.map((u) => (
                <CommandItem key={u.id} value={`user-${u.id}-${u.detail}`}
                  onSelect={() => { setPaletteOpen(false); navigate(`/admin/console/users?user=${u.id}`); }}>
                  {u.label} · {u.detail}
                </CommandItem>
              ))}
            </CommandGroup>
          )}
        </CommandList>
      </CommandDialog>
    </div>
  );
}

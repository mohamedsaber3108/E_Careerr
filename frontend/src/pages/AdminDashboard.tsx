import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { BarChart3, Briefcase, Search, ArrowLeft, ImageIcon, Settings, TrendingUp, Clock, RefreshCw, Users, Loader2, Upload, LayoutDashboard, Building2, Star, ShieldCheck, Database, Globe, GitCompare, Brain, Bot, Mic, Zap, Bell, Package, Lock, Activity, MessageSquare, Send, Scale } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Badge } from "@/components/ui/badge";
import { AdminSourcesManager } from "@/components/admin/AdminSourcesManager";
import { AdminMediaManager } from "@/components/admin/AdminMediaManager";
import { AdminAlertsBanner } from "@/components/admin/AdminAlertsBanner";
import { AdminRolesManager } from "@/components/admin/AdminRolesManager";
import { useAdminStats, fetchActivityLogs } from "@/hooks/use-admin-stats";
import { useFeatureFlags } from "@/hooks/use-feature-flags";
import { useTheme } from "@/hooks/use-theme";
import { usePageMeta } from "@/hooks/use-seo";
import { useToast } from "@/hooks/use-toast";
import { apiRequest } from "@/services/client";
import { formatDistanceToNow } from "date-fns";
import { ar as arLocale } from "date-fns/locale";
import { useEffect } from "react";
import { AdminAuditLog } from "@/components/admin/AdminAuditLog";
import AnalyticsTab from "./admin/modules/AnalyticsModule";
import CsvImportTab from "./admin/modules/CsvImportModule";
import { OverviewView } from "./admin/modules/OverviewModule";
import JobsModule from "./admin/modules/JobsModule";
import TalentTab from "./admin/modules/TalentModule";
import VerificationTab from "./admin/modules/VerificationModule";
import MatchingTab from "./admin/modules/MatchingModule";
import InterviewsTab from "./admin/modules/InterviewsModule";
import AiCenterTab from "./admin/modules/AiCenterModule";
import SystemHealthTab from "./admin/modules/SystemHealthModule";
import ScrapingDashboardTab from "./admin/modules/ScrapingModule";
import CeleryBeatTab from "./admin/modules/AutomationsModule";
import { GdprDashboardTab } from "./admin/modules/SecurityModule";
import AdminSearchTab from "./admin/modules/AdminSearchModule";
import CopilotTab from "./admin/modules/CopilotModule";

type AdminTab =
  | 'overview' | 'users' | 'companies' | 'talent'
  | 'jobs' | 'verification' | 'sources' | 'scraping'
  | 'matching' | 'ai-center' | 'rashid' | 'interviews'
  | 'automations' | 'notifications' | 'analytics'
  | 'packages' | 'security' | 'search-admin' | 'system-health' | 'settings'
  | 'copilot' | 'audit';

/** Every valid tab id — used to validate the `?tab=` deep-link param so an
 * unknown/stale value falls back to "overview" instead of rendering blank. */
const ADMIN_TABS: AdminTab[] = [
  'overview', 'users', 'companies', 'talent',
  'jobs', 'verification', 'sources', 'scraping',
  'matching', 'ai-center', 'rashid', 'interviews',
  'automations', 'notifications', 'analytics',
  'packages', 'security', 'search-admin', 'system-health', 'settings',
  'copilot', 'audit',
];
function isAdminTab(value: string | null): value is AdminTab {
  return !!value && (ADMIN_TABS as string[]).includes(value);
}

function UsersTab() {
  const isAr = useTheme().lang === "ar";
  const [users, setUsers] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [searchTerm, setSearchTerm] = useState("");
  const [searching, setSearching] = useState(false);
  const [selectedUserId, setSelectedUserId] = useState<string | null>(null);
  const [timeline, setTimeline] = useState<any[] | null>(null);
  const [timelineLoading, setTimelineLoading] = useState(false);

  const fetchUsers = async (search?: string) => {
    setSearching(true);
    try {
      const params = search ? `?search=${encodeURIComponent(search)}` : "";
      const data = await apiRequest<any>(`/admin-api/users/${params}`);
      setUsers(Array.isArray(data) ? data : data?.results || []);
    } catch {
      setUsers([]);
    } finally {
      setSearching(false);
      setLoading(false);
    }
  };

  useEffect(() => { fetchUsers(); }, []);

  const handleSearch = () => {
    if (searchTerm.length < 2 && searchTerm.length > 0) return;
    fetchUsers(searchTerm || undefined);
  };

  const loadTimeline = async (userId: string) => {
    setSelectedUserId(userId);
    setTimelineLoading(true);
    try {
      const data = await apiRequest<any>(`/admin-api/users/${userId}/timeline/`);
      setTimeline(Array.isArray(data) ? data : data?.events || []);
    } catch {
      setTimeline([]);
    } finally {
      setTimelineLoading(false);
    }
  };

  if (loading) return <div className="flex justify-center py-12"><Loader2 className="h-6 w-6 animate-spin text-muted-foreground" /></div>;

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Users className="h-5 w-5 text-primary" />
        <h2 className="text-heading-3">{isAr ? "إدارة المستخدمين" : "User Management"}</h2>
      </div>

      <Card><CardContent className="p-5 space-y-4">
        <h3 className="text-body font-medium">{isAr ? "البحث عن مستخدمين" : "Search Users"}</h3>
        <div className="flex gap-2 max-w-lg">
          <Input
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder={isAr ? "ابحث بالاسم أو البريد الإلكتروني..." : "Search by name or email..."}
            onKeyDown={(e) => e.key === "Enter" && handleSearch()}
            className="rounded-xl"
          />
          <Button onClick={handleSearch} disabled={searching}>
            {searching ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
          </Button>
        </div>
      </CardContent></Card>

      <Card><CardContent className="p-5">
        <h3 className="text-body font-medium mb-4">{isAr ? `المستخدمون (${users.length})` : `Users (${users.length})`}</h3>
        {users.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-caption">
              <thead><tr className="border-b">
                <th className="text-start p-3 font-medium">{isAr ? "البريد الإلكتروني" : "Email"}</th>
                <th className="text-start p-3 font-medium">{isAr ? "الاسم" : "Name"}</th>
                <th className="text-start p-3 font-medium">{isAr ? "الدور" : "Role"}</th>
                <th className="text-start p-3 font-medium">{isAr ? "نشط" : "Active"}</th>
                <th className="text-start p-3 font-medium">{isAr ? "تاريخ الانضمام" : "Joined"}</th>
                <th className="text-start p-3 font-medium">{isAr ? "الإجراءات" : "Actions"}</th>
              </tr></thead>
              <tbody>
                {users.map((user: any, i: number) => (
                  <tr key={user.id || i} className="border-b last:border-0 hover:bg-muted/50">
                    <td className="p-3">{user.email}</td>
                    <td className="p-3 text-muted-foreground">{[user.first_name, user.last_name].filter(Boolean).join(" ") || "—"}</td>
                    <td className="p-3"><Badge variant="outline" className="text-[10px]">{user.role}</Badge></td>
                    <td className="p-3">{user.is_active ? (isAr ? "نعم" : "Yes") : (isAr ? "لا" : "No")}</td>
                    <td className="p-3 text-muted-foreground whitespace-nowrap">
                      {user.date_joined ? formatDistanceToNow(new Date(user.date_joined), { addSuffix: true, locale: isAr ? arLocale : undefined }) : "—"}
                    </td>
                    <td className="p-3">
                      <Button variant="ghost" size="sm" onClick={() => loadTimeline(String(user.id))}>
                        {isAr ? "السجل الزمني" : "Timeline"}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-caption text-muted-foreground">{isAr ? "لا يوجد مستخدمون" : "No users found"}</p>
        )}
      </CardContent></Card>

      {selectedUserId && (
        <Card><CardContent className="p-5">
          <h3 className="text-body font-medium mb-3">{isAr ? "السجل الزمني للمستخدم" : "User Timeline"}</h3>
          {timelineLoading ? (
            <div className="flex justify-center py-6"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
          ) : timeline && timeline.length > 0 ? (
            <div className="space-y-2">
              {timeline.map((event: any, i: number) => (
                <div key={i} className="flex items-start gap-3 py-2 border-b last:border-0">
                  <Clock className="h-4 w-4 text-muted-foreground mt-0.5" />
                  <div>
                    <p className="text-caption font-medium">{event.action || event.type || (isAr ? "حدث" : "Event")}</p>
                    <p className="text-[10px] text-muted-foreground">{event.detail || event.description || ""}</p>
                    {event.created_at && (
                      <p className="text-[10px] text-muted-foreground">{formatDistanceToNow(new Date(event.created_at), { addSuffix: true, locale: isAr ? arLocale : undefined })}</p>
                    )}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-caption text-muted-foreground">{isAr ? "لا تتوفر بيانات للسجل الزمني" : "No timeline data available"}</p>
          )}
        </CardContent></Card>
      )}

      {/* O19-11.2: admin roles (view needs roles.view, changes need roles.manage) */}
      <AdminRolesManager />
    </div>
  );
}

function CompaniesTab() {
  const isAr = useTheme().lang === "ar";
  const [companies, setCompanies] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [selectedCompany, setSelectedCompany] = useState<any>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  useEffect(() => {
    apiRequest<any>("/admin-api/companies/")
      .then((data) => setCompanies(data?.results || []))
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, []);

  const loadDetail = async (uuid: string) => {
    setDetailLoading(true);
    try {
      const data = await apiRequest<any>(`/admin-api/companies/${uuid}/`);
      setSelectedCompany(data);
    } catch {
      setSelectedCompany(null);
    } finally {
      setDetailLoading(false);
    }
  };

  if (loading) return <div className="flex justify-center py-12"><Loader2 className="h-6 w-6 animate-spin text-muted-foreground" /></div>;
  if (error) return <div className="text-center p-8 text-muted-foreground">{isAr ? "تعذّر تحميل الشركات." : "Failed to load companies."}</div>;

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Building2 className="h-5 w-5 text-primary" />
        <h2 className="text-heading-3">{isAr ? "إدارة الشركات" : "Company Management"}</h2>
        <Badge variant="secondary">{isAr ? `${companies.length} شركة` : `${companies.length} companies`}</Badge>
      </div>

      {companies.length > 0 ? (
        <Card>
          <div className="overflow-x-auto">
            <table className="w-full text-caption">
              <thead>
                <tr className="border-b">
                  <th className="text-start p-3 font-medium">{isAr ? "الاسم" : "Name"}</th>
                  <th className="text-start p-3 font-medium">{isAr ? "المجال" : "Industry"}</th>
                  <th className="text-start p-3 font-medium">{isAr ? "الحجم" : "Size"}</th>
                  <th className="text-start p-3 font-medium">{isAr ? "الوظائف" : "Jobs"}</th>
                  <th className="text-start p-3 font-medium">{isAr ? "الحالة" : "Status"}</th>
                  <th className="text-start p-3 font-medium">{isAr ? "تاريخ الإنشاء" : "Created"}</th>
                </tr>
              </thead>
              <tbody>
                {companies.map((c: any) => (
                  <tr key={c.uuid} className="border-b last:border-0 hover:bg-muted/50 cursor-pointer" onClick={() => loadDetail(c.uuid)}>
                    <td className="p-3 font-medium">{c.name}</td>
                    <td className="p-3 text-muted-foreground">{c.industry || "—"}</td>
                    <td className="p-3 text-muted-foreground">{c.size || "—"}</td>
                    <td className="p-3"><Badge variant="secondary">{c.job_count ?? 0}</Badge></td>
                    <td className="p-3">
                      <Badge variant={c.status === "active" ? "default" : "outline"} className="capitalize">{c.status || (isAr ? "غير معروف" : "unknown")}</Badge>
                    </td>
                    <td className="p-3 text-muted-foreground whitespace-nowrap">
                      {c.created_at ? formatDistanceToNow(new Date(c.created_at), { addSuffix: true, locale: isAr ? arLocale : undefined }) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      ) : (
        <Card><CardContent className="p-8 text-center">
          <Building2 className="h-8 w-8 text-muted-foreground/40 mx-auto mb-2" />
          <p className="text-body text-muted-foreground">{isAr ? "لا توجد شركات مسجّلة بعد" : "No companies registered yet"}</p>
        </CardContent></Card>
      )}

      {detailLoading && (
        <div className="flex justify-center py-6"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
      )}
      {selectedCompany && !detailLoading && (
        <Card><CardContent className="p-5">
          <div className="flex items-center justify-between mb-4">
            <h3 className="text-body font-medium">{selectedCompany.name}</h3>
            <Button variant="ghost" size="sm" onClick={() => setSelectedCompany(null)}>{isAr ? "إغلاق" : "Close"}</Button>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
            {Object.entries(selectedCompany as Record<string, unknown>).filter(([k]) => !["uuid", "id"].includes(k)).map(([key, value]) => (
              <div key={key}>
                <p className="text-[10px] text-muted-foreground capitalize">{key.replace(/_/g, " ")}</p>
                <p className="text-caption mt-0.5">{typeof value === "object" ? JSON.stringify(value) : String(value ?? "—")}</p>
              </div>
            ))}
          </div>
        </CardContent></Card>
      )}
    </div>
  );
}

function RashidTab() {
  const isAr = useTheme().lang === "ar";
  const [rashidStats, setRashidStats] = useState<any>(null);
  const [aiCosts, setAiCosts] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      apiRequest<any>("/admin-api/rashid/stats/").catch(() => null),
      apiRequest<any>("/admin-api/ai-costs/").catch(() => null),
    ]).then(([rs, ai]) => {
      setRashidStats(rs);
      setAiCosts(ai);
    }).finally(() => setLoading(false));
  }, []);

  if (loading) return <div className="flex justify-center py-12"><Loader2 className="h-6 w-6 animate-spin text-muted-foreground" /></div>;

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Bot className="h-5 w-5 text-primary" />
        <h2 className="text-heading-3">{isAr ? "مساعد رشيد الذكي" : "Rasheed AI Assistant"}</h2>
      </div>

      {rashidStats && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
          {[
            { label: isAr ? "إجمالي المحادثات" : "Total Conversations", value: rashidStats.total_conversations },
            { label: isAr ? "تكلفة الذكاء الاصطناعي اليوم" : "Today's AI Cost", value: rashidStats.today_ai_costs?.cost != null ? `$${rashidStats.today_ai_costs.cost.toFixed(2)}` : "—" },
            { label: isAr ? "طلبات الذكاء الاصطناعي اليوم" : "Today's AI Calls", value: rashidStats.today_ai_costs?.calls ?? "—" },
          ].map((s) => (
            <Card key={s.label}><CardContent className="p-5">
              <p className="text-caption text-muted-foreground">{s.label}</p>
              <p className="text-heading-2 mt-1">{s.value ?? "—"}</p>
            </CardContent></Card>
          ))}
        </div>
      )}

      {rashidStats?.by_mode && Object.keys(rashidStats.by_mode).length > 0 && (
        <Card><CardContent className="p-5">
          <h3 className="text-body font-medium mb-4">{isAr ? "المحادثات حسب النمط" : "Conversations by Mode"}</h3>
          <div className="space-y-2">
            {Object.entries(rashidStats.by_mode as Record<string, number>).map(([mode, count]) => (
              <div key={mode} className="flex items-center justify-between py-2 border-b last:border-0">
                <span className="text-caption capitalize">{mode.replace(/_/g, " ")}</span>
                <Badge variant="secondary">{String(count)}</Badge>
              </div>
            ))}
          </div>
        </CardContent></Card>
      )}

      {rashidStats?.recent_conversations?.length > 0 && (
        <Card><CardContent className="p-5">
          <h3 className="text-body font-medium mb-4">{isAr ? "أحدث المحادثات" : "Recent Conversations"}</h3>
          <div className="overflow-x-auto">
            <table className="w-full text-caption">
              <thead><tr className="border-b">
                <th className="text-start p-3 font-medium">{isAr ? "المستخدم" : "User"}</th>
                <th className="text-start p-3 font-medium">{isAr ? "النمط" : "Mode"}</th>
                <th className="text-start p-3 font-medium">{isAr ? "العنوان" : "Title"}</th>
              </tr></thead>
              <tbody>
                {rashidStats.recent_conversations.map((c: any, i: number) => (
                  <tr key={c.id || i} className="border-b last:border-0">
                    <td className="p-3">{c.user_email}</td>
                    <td className="p-3"><Badge variant="outline" className="text-[10px]">{c.mode}</Badge></td>
                    <td className="p-3 text-muted-foreground truncate max-w-[200px]">{c.title || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent></Card>
      )}

      <Card><CardContent className="p-5">
        <h3 className="text-body font-medium mb-4">{isAr ? "تكلفة ميزات الذكاء الاصطناعي" : "AI Feature Costs"}</h3>
        {aiCosts?.feature_costs ? (
          <div className="space-y-3">
            {Object.entries(aiCosts.feature_costs as Record<string, any>).map(([feature, cost]) => (
              <div key={feature} className="flex items-center justify-between py-2 border-b last:border-0">
                <span className="text-caption capitalize">{feature.replace(/_/g, " ")}</span>
                <Badge variant="secondary">${typeof cost === "number" ? cost.toFixed(4) : String(cost)}</Badge>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-caption text-muted-foreground">{isAr ? "لا تتوفر بيانات عن تكلفة الذكاء الاصطناعي" : "No AI cost data available"}</p>
        )}
      </CardContent></Card>
    </div>
  );
}

function NotificationsTab() {
  const isAr = useTheme().lang === "ar";
  const [notifStats, setNotifStats] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [broadcastTitle, setBroadcastTitle] = useState("");
  const [broadcastMessage, setBroadcastMessage] = useState("");

  useEffect(() => {
    apiRequest<any>("/admin-api/notifications/stats/")
      .then(setNotifStats)
      .catch(() => null)
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Bell className="h-5 w-5 text-primary" />
        <h2 className="text-heading-3">{isAr ? "مركز الإشعارات" : "Notification Center"}</h2>
      </div>

      <Card><CardContent className="p-5 space-y-4">
        <h3 className="text-body font-medium">{isAr ? "إشعار عام" : "Broadcast Notification"}</h3>
        <p className="text-caption text-muted-foreground">{isAr ? "أرسل إشعاراً إلى جميع المستخدمين النشطين." : "Send a notification to all active users."}</p>
        <div className="space-y-3 max-w-lg">
          <Input
            value={broadcastTitle}
            onChange={(e) => setBroadcastTitle(e.target.value)}
            placeholder={isAr ? "عنوان الإشعار" : "Notification title"}
            className="rounded-xl"
          />
          <Input
            value={broadcastMessage}
            onChange={(e) => setBroadcastMessage(e.target.value)}
            placeholder={isAr ? "نص الإشعار" : "Notification message"}
            className="rounded-xl"
          />
          <Button
            disabled={!broadcastTitle.trim()}
            onClick={async () => {
              try {
                const res = await apiRequest<any>("/admin-api/notifications/broadcast/", {
                  method: "POST",
                  body: { title: broadcastTitle, body: broadcastMessage },
                });
                setBroadcastTitle("");
                setBroadcastMessage("");
                alert(isAr ? `تم إرسال الإشعار العام إلى ${res?.sent_to ?? "جميع"} المستخدمين` : `Broadcast sent to ${res?.sent_to ?? "all"} users`);
              } catch { alert(isAr ? "تعذّر إرسال الإشعار العام" : "Failed to send broadcast"); }
            }}
          >
            <Send className="h-4 w-4 me-1.5 rtl:-scale-x-100" /> {isAr ? "إرسال الإشعار العام" : "Send Broadcast"}
          </Button>
        </div>
      </CardContent></Card>

      {notifStats && (
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
          {[
            { label: isAr ? "إجمالي الإشعارات" : "Total Notifications", value: notifStats.total_notifications },
            { label: isAr ? "غير المقروءة" : "Unread", value: notifStats.unread_count },
          ].map((s) => (
            <Card key={s.label}><CardContent className="p-5">
              <p className="text-caption text-muted-foreground">{s.label}</p>
              <p className="text-heading-2 mt-1">{s.value ?? "—"}</p>
            </CardContent></Card>
          ))}
        </div>
      )}

      {notifStats?.by_type && Object.keys(notifStats.by_type).length > 0 && (
        <Card><CardContent className="p-5">
          <h3 className="text-body font-medium mb-4">{isAr ? "حسب النوع" : "By Type"}</h3>
          <div className="space-y-2">
            {Object.entries(notifStats.by_type as Record<string, number>).map(([type, count]) => (
              <div key={type} className="flex items-center justify-between py-2 border-b last:border-0">
                <span className="text-caption capitalize">{(type || "unknown").replace(/_/g, " ")}</span>
                <Badge variant="secondary">{String(count)}</Badge>
              </div>
            ))}
          </div>
        </CardContent></Card>
      )}

      <Card><CardContent className="p-5">
        <h3 className="text-body font-medium mb-4">{isAr ? "أحدث الإشعارات" : "Recent Notifications"}</h3>
        {loading ? (
          <div className="flex justify-center py-6"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
        ) : notifStats?.recent_notifications?.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-caption">
              <thead><tr className="border-b">
                <th className="text-start p-3 font-medium">{isAr ? "المستخدم" : "User"}</th>
                <th className="text-start p-3 font-medium">{isAr ? "العنوان" : "Title"}</th>
                <th className="text-start p-3 font-medium">{isAr ? "النوع" : "Type"}</th>
                <th className="text-start p-3 font-medium">{isAr ? "مقروء" : "Read"}</th>
                <th className="text-start p-3 font-medium">{isAr ? "الوقت" : "When"}</th>
              </tr></thead>
              <tbody>
                {notifStats.recent_notifications.map((n: any, i: number) => (
                  <tr key={n.id || i} className="border-b last:border-0">
                    <td className="p-3">{n.user_email}</td>
                    <td className="p-3 truncate max-w-[200px]">{n.title}</td>
                    <td className="p-3"><Badge variant="outline" className="text-[10px]">{n.type || "—"}</Badge></td>
                    <td className="p-3">{n.is_read ? (isAr ? "نعم" : "Yes") : (isAr ? "لا" : "No")}</td>
                    <td className="p-3 text-muted-foreground whitespace-nowrap">
                      {n.created_at ? formatDistanceToNow(new Date(n.created_at), { addSuffix: true, locale: isAr ? arLocale : undefined }) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-caption text-muted-foreground">{isAr ? "لا توجد إشعارات بعد" : "No notifications yet"}</p>
        )}
      </CardContent></Card>
    </div>
  );
}

function PackagesTab() {
  const isAr = useTheme().lang === "ar";
  const [plans, setPlans] = useState<any[]>([]);
  const [subscriptions, setSubscriptions] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      apiRequest<any>("/admin-api/plans/").catch(() => ({ results: [] })),
      apiRequest<any>("/admin-api/subscriptions/").catch(() => ({ results: [] })),
    ]).then(([p, s]) => {
      setPlans(p?.results || p || []);
      setSubscriptions(s?.results || s || []);
    }).finally(() => setLoading(false));
  }, []);

  if (loading) return <div className="flex justify-center py-12"><Loader2 className="h-6 w-6 animate-spin text-muted-foreground" /></div>;

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Package className="h-5 w-5 text-primary" />
        <h2 className="text-heading-3">{isAr ? "الباقات والاستحقاقات" : "Packages & Entitlements"}</h2>
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div>
          <h3 className="text-body font-medium mb-3">{isAr ? `خطط الاشتراك (${plans.length})` : `Subscription Plans (${plans.length})`}</h3>
          {plans.length ? (
            <div className="space-y-2">
              {plans.map((plan: any) => (
                <Card key={plan.uuid}>
                  <CardContent className="p-4">
                    <div className="flex items-center justify-between">
                      <div>
                        <p className="font-medium">{plan.name}</p>
                        <p className="text-xs text-muted-foreground">{plan.description || (isAr ? "لا يوجد وصف" : "No description")}</p>
                      </div>
                      <Badge variant={plan.is_active ? "default" : "secondary"}>
                        {plan.is_active ? (isAr ? "نشطة" : "Active") : (isAr ? "غير نشطة" : "Inactive")}
                      </Badge>
                    </div>
                    <div className="flex gap-3 mt-2 text-xs text-muted-foreground">
                      <span>{isAr ? "الوظائف" : "Jobs"}: {plan.job_posting_limit || "∞"}</span>
                      <span>{isAr ? "البحث" : "Search"}: {plan.candidate_search_limit || "∞"}</span>
                      <span>{isAr ? "الذكاء الاصطناعي" : "AI"}: {plan.ai_features_enabled ? (isAr ? "نعم" : "Yes") : (isAr ? "لا" : "No")}</span>
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          ) : (
            <Card><CardContent className="p-6 text-center text-muted-foreground">{isAr ? "لم يتم إنشاء أي خطط بعد" : "No plans created yet"}</CardContent></Card>
          )}
        </div>
        <div>
          <h3 className="text-body font-medium mb-3">{isAr ? `اشتراكات الشركات (${subscriptions.length})` : `Company Subscriptions (${subscriptions.length})`}</h3>
          {subscriptions.length ? (
            <div className="space-y-2">
              {subscriptions.map((sub: any) => (
                <Card key={sub.uuid}>
                  <CardContent className="p-4">
                    <div className="flex items-center justify-between">
                      <div>
                        <p className="font-medium">{sub.company_name}</p>
                        <p className="text-xs text-muted-foreground">{isAr ? "الباقة" : "Plan"}: {sub.plan_name}</p>
                      </div>
                      <Badge variant={sub.status === "active" ? "default" : "secondary"} className="capitalize">
                        {sub.status}
                      </Badge>
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          ) : (
            <Card><CardContent className="p-6 text-center text-muted-foreground">{isAr ? "لا توجد اشتراكات بعد" : "No subscriptions yet"}</CardContent></Card>
          )}
        </div>
      </div>
    </div>
  );
}

export default function AdminDashboard() {

  const { lang } = useTheme();
  const { toast } = useToast();
  const isAr = lang === "ar";
  usePageMeta(
    isAr ? "لوحة الإدارة" : "Admin Dashboard",
    isAr ? "لوحة إدارة USAM Jobs: إدارة الوظائف والمصادر وإعدادات المنصة." : "USAM Jobs admin panel — manage jobs, sources, and platform settings.",
  );
  // The active section is driven by `?tab=` so every admin screen has a
  // stable, bookmarkable, refreshable, directly-shareable URL (e.g.
  // /admin?tab=rashid) instead of resetting to "overview" on every reload.
  const [searchParams, setSearchParams] = useSearchParams();
  const rawTab = searchParams.get("tab");
  const activeTab: AdminTab = isAdminTab(rawTab) ? rawTab : "overview";
  const setActiveTab = (tab: AdminTab) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      next.set("tab", tab);
      return next;
    });
  };

  const { stats, charts, isLoading: statsLoading, error: statsError, reload: reloadStats } = useAdminStats();
  const { flags, isLoading: flagsLoading, toggleFlag } = useFeatureFlags();

  // Activity logs state
  const [logs, setLogs] = useState<any[]>([]);
  const [logsLoading, setLogsLoading] = useState(false);

  useEffect(() => {
    if (activeTab === "security") {
      setLogsLoading(true);
      fetchActivityLogs(1).then(setLogs).catch(() => {}).finally(() => setLogsLoading(false));
    }
  }, [activeTab]);

  const navGroups = [
    {
      label: isAr ? "المنصة" : "Platform",
      items: [
        { icon: LayoutDashboard, label: isAr ? "نظرة عامة" : "Overview", tab: "overview" as AdminTab },
        { icon: Users, label: isAr ? "المستخدمون" : "Users", tab: "users" as AdminTab },
        { icon: Building2, label: isAr ? "الشركات" : "Companies", tab: "companies" as AdminTab },
        { icon: Star, label: isAr ? "المواهب" : "Talent", tab: "talent" as AdminTab },
      ],
    },
    {
      label: isAr ? "المحتوى" : "Content",
      items: [
        { icon: Briefcase, label: isAr ? "الوظائف" : "Jobs", tab: "jobs" as AdminTab },
        { icon: ShieldCheck, label: isAr ? "التحقق" : "Verification", tab: "verification" as AdminTab },
        { icon: Database, label: isAr ? "المصادر" : "Sources", tab: "sources" as AdminTab },
        { icon: Globe, label: isAr ? "الجمع الآلي" : "Scraping", tab: "scraping" as AdminTab },
      ],
    },
    {
      label: isAr ? "الذكاء" : "Intelligence",
      items: [
        { icon: GitCompare, label: isAr ? "المطابقة" : "Matching", tab: "matching" as AdminTab },
        { icon: Brain, label: isAr ? "مركز الذكاء الاصطناعي" : "AI Center", tab: "ai-center" as AdminTab },
        { icon: Bot, label: isAr ? "رشيد" : "Rasheed", tab: "rashid" as AdminTab },
        { icon: Mic, label: isAr ? "المقابلات" : "Interviews", tab: "interviews" as AdminTab },
        { icon: MessageSquare, label: isAr ? "المساعد" : "Copilot", tab: "copilot" as AdminTab },
      ],
    },
    {
      label: isAr ? "العمليات" : "Operations",
      items: [
        { icon: Zap, label: isAr ? "الأتمتة" : "Automations", tab: "automations" as AdminTab },
        { icon: Bell, label: isAr ? "الإشعارات" : "Notifications", tab: "notifications" as AdminTab },
        { icon: BarChart3, label: isAr ? "التحليلات" : "Analytics", tab: "analytics" as AdminTab },
      ],
    },
    {
      label: isAr ? "الإدارة" : "Administration",
      items: [
        { icon: Package, label: isAr ? "الباقات" : "Packages", tab: "packages" as AdminTab },
        { icon: Lock, label: isAr ? "الأمان" : "Security", tab: "security" as AdminTab },
        { icon: ShieldCheck, label: isAr ? "سجل التدقيق" : "Audit Log", tab: "audit" as AdminTab },
        { icon: Search, label: isAr ? "البحث" : "Search", tab: "search-admin" as AdminTab },
        { icon: Activity, label: isAr ? "صحة النظام" : "System Health", tab: "system-health" as AdminTab },
        { icon: Settings, label: isAr ? "الإعدادات" : "Settings", tab: "settings" as AdminTab },
      ],
    },
  ];

  // Separate real ROUTES (not tabs within this page) that belong in the same
  // sidebar for discoverability — e.g. /admin/finance is a fully built page
  // that previously had no link anywhere in the admin UI.
  const externalAdminLinks = [
    { icon: TrendingUp, label: isAr ? "مركز التحكم المالي" : "Financial Control Center", to: "/admin/finance" },
    { icon: Scale, label: isAr ? "مركز التحكم القانوني" : "Legal Control Plane", to: "/admin/legal" },
  ];

  const allNavItems = navGroups.flatMap(g => g.items);
  const activeNavItem = allNavItems.find(item => item.tab === activeTab);

  const handleToggleFlag = async (id: string, enabled: boolean, label: string) => {
    const { error } = await toggleFlag(id, enabled);
    if (error) {
      toast({ title: isAr ? "تعذّر التحديث" : "Failed to update", description: (error as any).message, variant: "destructive" });
    } else {
      toast({ title: isAr ? `${label}: ${enabled ? "تم التفعيل" : "تم التعطيل"}` : `${label} ${enabled ? "enabled" : "disabled"}` });
    }
  };

  return (
    <div className="min-h-screen flex bg-background">
      {/* Sidebar */}
      <aside className="hidden lg:flex w-60 border-e bg-surface-1 flex-col shrink-0 sticky top-0 h-screen">
        <div className="p-5 border-b">
          <div className="flex items-center gap-2">
            <img src="/favicon.svg?v=2" alt="" width={32} height={32} className="h-8 w-8" />
            <span className="font-semibold text-foreground">USAM Jobs</span>
          </div>
          <p className="text-caption text-muted-foreground mt-1">{isAr ? "لوحة الإدارة" : "Admin Panel"}</p>
        </div>
        <nav className="flex-1 p-3 space-y-0.5 overflow-y-auto">
          {navGroups.map((group) => (
            <div key={group.label}>
              <p className="px-3 pt-4 pb-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground/60 first:pt-1">
                {group.label}
              </p>
              {group.items.map((item) => (
                <button
                  key={item.tab}
                  onClick={() => setActiveTab(item.tab)}
                  className={`flex items-center gap-2.5 w-full px-3 py-2 rounded-lg text-caption font-medium transition-colors ${
                    activeTab === item.tab
                      ? "bg-primary text-primary-foreground"
                      : "text-foreground/70 hover:bg-accent hover:text-foreground"
                  }`}
                >
                  <item.icon className="h-4 w-4" />
                  {item.label}
                </button>
              ))}
            </div>
          ))}
          <div>
            <p className="px-3 pt-4 pb-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground/60">
              {isAr ? "المالية" : "Finance"}
            </p>
            {externalAdminLinks.map((item) => (
              <Link
                key={item.to}
                to={item.to}
                className="flex items-center gap-2.5 w-full px-3 py-2 rounded-lg text-caption font-medium text-foreground/70 hover:bg-accent hover:text-foreground transition-colors"
              >
                <item.icon className="h-4 w-4" />
                {item.label}
              </Link>
            ))}
          </div>
        </nav>
        <div className="p-3 border-t">
          <Button variant="ghost" size="sm" className="w-full justify-start gap-2 text-caption" asChild>
            <Link to="/">
              <ArrowLeft className="h-3.5 w-3.5 rtl:rotate-180" /> {isAr ? "العودة إلى الموقع" : "Back to site"}
            </Link>
          </Button>
        </div>
      </aside>

      {/* Main */}
      <main className="flex-1 overflow-auto">
        <header className="border-b bg-card/95 glass sticky top-0 z-40">
          <div className="flex items-center justify-between px-6 h-14">
            <div className="flex items-center gap-4">
              <div className="flex lg:hidden gap-1 overflow-x-auto">
                {allNavItems.map((item) => (
                  <Button
                    key={item.tab}
                    variant={activeTab === item.tab ? "default" : "ghost"}
                    size="sm"
                    onClick={() => setActiveTab(item.tab)}
                    className="text-caption rounded-lg shrink-0"
                  >
                    {item.label}
                  </Button>
                ))}
              </div>
              <h1 className="text-heading-3 hidden lg:block">{activeNavItem?.label ?? activeTab}</h1>
            </div>
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" className="rounded-lg" onClick={reloadStats}>
                <RefreshCw className="h-3.5 w-3.5 me-1" /> {isAr ? "تحديث" : "Refresh"}
              </Button>
              <Button variant="outline" size="sm" className="rounded-lg" asChild>
                <Link to="/">{isAr ? "الموقع العام" : "Public Site"}</Link>
              </Button>
            </div>
          </div>
        </header>

        <div className="p-6">
          {/* Live ops alerts (decision-support) — shown on every tab */}
          <AdminAlertsBanner />

          {/* OVERVIEW */}
          {activeTab === "overview" && (
            <OverviewView stats={stats} charts={charts} statsLoading={statsLoading} statsError={statsError} reloadStats={reloadStats} />
          )}

          {/* JOBS TABLE */}
          {activeTab === "jobs" && <JobsModule />}

          {/* SOURCES */}
          {activeTab === "sources" && <AdminSourcesManager />}

          {/* SETTINGS - Feature Flags + Media + Import */}
          {activeTab === "settings" && (
            <div className="space-y-8">
              <div className="max-w-2xl">
                <Card>
                  <CardContent className="p-5">
                    <h3 className="text-body font-medium mb-4">{isAr ? "مفاتيح الميزات" : "Feature Flags"}</h3>
                    {flagsLoading ? (
                      <div className="flex justify-center py-6">
                        <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
                      </div>
                    ) : (
                      <div className="space-y-4">
                        {flags.map((flag) => (
                          <div key={flag.id} className="flex items-center justify-between py-2 border-b last:border-0">
                            <div>
                              <p className="text-body font-medium">{flag.label}</p>
                              {flag.description && (
                                <p className="text-caption text-muted-foreground">{flag.description}</p>
                              )}
                              <Badge variant="outline" className="text-[10px] mt-1">{flag.key}</Badge>
                            </div>
                            <Switch
                              checked={flag.is_enabled}
                              onCheckedChange={(checked) => handleToggleFlag(flag.uuid, checked, flag.label)}
                            />
                          </div>
                        ))}
                      </div>
                    )}
                  </CardContent>
                </Card>
              </div>

              {/* Media Library (moved from standalone media tab) */}
              <div>
                <h3 className="text-body font-medium mb-4 flex items-center gap-2">
                  <ImageIcon className="h-4 w-4 text-muted-foreground" /> {isAr ? "مكتبة الوسائط" : "Media Library"}
                </h3>
                <AdminMediaManager />
              </div>

              {/* CSV Import (moved from standalone import tab) */}
              <div>
                <h3 className="text-body font-medium mb-4 flex items-center gap-2">
                  <Upload className="h-4 w-4 text-muted-foreground" /> {isAr ? "استيراد CSV" : "CSV Import"}
                </h3>
                <CsvImportTab />
              </div>
            </div>
          )}

          {/* ANALYTICS */}
          {activeTab === "analytics" && <AnalyticsTab />}

          {/* SECURITY (includes GDPR dashboard + activity logs) */}
          {activeTab === "security" && <GdprDashboardTab logs={logs} logsLoading={logsLoading} />}

          {/* AUDIT LOG (O19-11.3, read only, needs audit.view) */}
          {activeTab === "audit" && <AdminAuditLog />}

          {/* SYSTEM HEALTH */}
          {activeTab === "system-health" && <SystemHealthTab />}

          {/* SCRAPING */}
          {activeTab === "scraping" && <ScrapingDashboardTab />}

          {/* AI CENTER */}
          {activeTab === "ai-center" && <AiCenterTab />}

          {/* ADMIN MANAGEMENT TABS */}
          {activeTab === "users" && <UsersTab />}
          {activeTab === "companies" && <CompaniesTab />}
          {activeTab === "talent" && <TalentTab />}
          {activeTab === "verification" && <VerificationTab />}
          {activeTab === "matching" && <MatchingTab />}
          {activeTab === "rashid" && <RashidTab />}
          {activeTab === "interviews" && <InterviewsTab />}
          {activeTab === "automations" && <CeleryBeatTab />}
          {activeTab === "notifications" && <NotificationsTab />}
          {activeTab === "packages" && <PackagesTab />}
          {activeTab === "search-admin" && <AdminSearchTab />}
          {activeTab === "copilot" && <CopilotTab />}
        </div>
      </main>
    </div>
  );
}

import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { AppShell } from '@/components/shells/AppShell';
import { apiRequest } from '@/services/client';
import { useTheme } from '@/hooks/use-theme';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
  DollarSign, TrendingUp, AlertTriangle, CheckCircle2,
  Bell, BarChart3, Search, ArrowUp, ArrowDown, Minus,
} from 'lucide-react';
import { motion } from 'framer-motion';
import { formatNumber } from "@/lib/format";
import { QueryState } from '@/components/states/QueryState';

interface MarketRate {
  id: number;
  role: string;
  location: string;
  experience_level: string;
  currency: string;
  percentile_25: string | null;
  percentile_50: string | null;
  percentile_75: string | null;
  percentile_90: string | null;
  sample_size: number;
  data_last_updated?: string | null;
  insufficient_data?: boolean;
  min_sample_size?: number;
}

interface BenchmarkResult {
  market_median?: string;
  market_25th?: string;
  market_75th?: string;
  percentile_rank?: number;
  is_underpaid?: string;
  role: string;
  location: string;
  experience_level: string;
  currency?: string;
  sample_size?: number;
  min_sample_size?: number;
  data_last_updated?: string | null;
  insufficient_data?: boolean;
}

// FT-14: show the real currency (EGP first), never a fixed "$".
function moneyText(value: string | null | undefined, currency: string | undefined, isAr: boolean) {
  if (value == null) return '—';
  return `${formatNumber(Number(value), isAr)} ${currency || ''}`.trim();
}

// Amount plus a Latin currency code inside Arabic text: isolate it so RTL does not reorder it.
function money(value: string | null | undefined, currency: string | undefined, isAr: boolean) {
  return <bdi dir="ltr" data-testid="salary-amount">{moneyText(value, currency, isAr)}</bdi>;
}

function shortDate(iso: string | null | undefined, isAr: boolean) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleDateString(isAr ? 'ar-EG' : 'en-GB', { year: 'numeric', month: 'short', day: 'numeric' });
}

function DataFacts({ sample, date, isAr }: { sample?: number; date?: string | null; isAr: boolean }) {
  const when = shortDate(date, isAr);
  return (
    <p className="text-xs text-muted-foreground" data-testid="salary-facts">
      {isAr ? `مبني على ${sample ?? 0} وظيفة` : `Based on ${sample ?? 0} job postings`}
      {when ? (isAr ? ` · آخر تحديث ${when}` : ` · updated ${when}`) : ''}
    </p>
  );
}

function NotEnoughData({ sample, min, isAr }: { sample?: number; min?: number; isAr: boolean }) {
  return (
    <div className="text-center py-4 text-muted-foreground" data-testid="salary-insufficient" role="status">
      <p className="font-medium text-foreground">{isAr ? 'لا توجد بيانات كافية' : 'Not enough data yet'}</p>
      <p className="text-sm mt-1">
        {isAr
          ? `لدينا ${sample ?? 0} وظيفة فقط، ونحتاج ${min ?? 3} على الأقل. جرّب مدينة أوسع أو مسمى أعم.`
          : `We have ${sample ?? 0} postings and need at least ${min ?? 3}. Try a wider city or a more general title.`}
      </p>
    </div>
  );
}

interface SalaryInsight {
  id: number;
  insight_type: string;
  title: string;
  description: string;
  priority: string;
  is_actionable: boolean;
}

interface SalaryAlert {
  id: number;
  alert_type: string;
  title: string;
  description: string;
  impact: string;
  is_read: boolean;
  is_resolved: boolean;
}

function BenchmarkCard({ isAr }: { isAr: boolean }) {
  const [form, setForm] = useState({
    role: '',
    location: '',
    experience_level: 'mid',
    salary_min: '',
    salary_max: '',
  });

  const benchmark = useMutation({
    mutationFn: () =>
      apiRequest<BenchmarkResult>(`/salary/benchmark/?${new URLSearchParams(form).toString()}`),
  });

  const result = benchmark.data;

  const underpaidLabel: Record<string, { icon: typeof ArrowUp; color: string; text: string; textAr: string }> = {
    yes: { icon: ArrowDown, color: 'text-destructive', text: 'Below Market', textAr: 'أقل من السوق' },
    maybe: { icon: Minus, color: 'text-warning', text: 'Near Market', textAr: 'قريب من السوق' },
    fair: { icon: CheckCircle2, color: 'text-success', text: 'Fair', textAr: 'عادل' },
    above: { icon: ArrowUp, color: 'text-primary', text: 'Above Market', textAr: 'أعلى من السوق' },
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <BarChart3 className="h-5 w-5 text-primary" />
          {isAr ? 'مقارنة راتبك بالسوق' : 'Benchmark Your Salary'}
        </CardTitle>
      </CardHeader>
      <CardContent>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 mb-4">
          <Input
            placeholder={isAr ? 'المسمى الوظيفي' : 'Job title / role'}
            value={form.role}
            onChange={(e) => setForm(p => ({ ...p, role: e.target.value }))}
          />
          <Input
            placeholder={isAr ? 'الموقع' : 'Location'}
            value={form.location}
            onChange={(e) => setForm(p => ({ ...p, location: e.target.value }))}
          />
          <select
            className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
            value={form.experience_level}
            onChange={(e) => setForm(p => ({ ...p, experience_level: e.target.value }))}
          >
            <option value="entry">{isAr ? 'مبتدئ' : 'Entry'}</option>
            <option value="mid">{isAr ? 'متوسط' : 'Mid-level'}</option>
            <option value="senior">{isAr ? 'خبير' : 'Senior'}</option>
            <option value="lead">{isAr ? 'قيادي' : 'Lead'}</option>
          </select>
          <Input
            type="number"
            placeholder={isAr ? 'الحد الأدنى للراتب' : 'Your salary min'}
            value={form.salary_min}
            onChange={(e) => setForm(p => ({ ...p, salary_min: e.target.value }))}
          />
          <Input
            type="number"
            placeholder={isAr ? 'الحد الأقصى للراتب' : 'Your salary max'}
            value={form.salary_max}
            onChange={(e) => setForm(p => ({ ...p, salary_max: e.target.value }))}
          />
          <Button
            onClick={() => benchmark.mutate()}
            disabled={!form.role || !form.location || benchmark.isPending}
            className="h-10"
          >
            <Search className="h-4 w-4 me-2" />
            {benchmark.isPending ? (isAr ? 'جاري البحث...' : 'Searching...') : (isAr ? 'قارن' : 'Compare')}
          </Button>
        </div>

        {benchmark.isError && (
          <div className="text-center py-6 text-muted-foreground">
            {isAr ? 'لا توجد بيانات سوقية لهذا الدور والموقع' : 'No market data found for this role and location'}
          </div>
        )}

        {result && result.insufficient_data && (
          <div className="mt-4">
            <NotEnoughData sample={result.sample_size} min={result.min_sample_size} isAr={isAr} />
            <div className="text-center"><DataFacts sample={result.sample_size} date={result.data_last_updated} isAr={isAr} /></div>
          </div>
        )}

        {result && !result.insufficient_data && (
          <>
          <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            className="grid grid-cols-2 lg:grid-cols-4 gap-4 mt-4"
          >
            <div className="text-center p-4 rounded-lg bg-muted/50">
              <p className="text-sm text-muted-foreground mb-1">{isAr ? 'الشريحة 25' : '25th Percentile'}</p>
              <p className="text-xl font-bold">{money(result.market_25th, result.currency, isAr)}</p>
            </div>
            <div className="text-center p-4 rounded-lg bg-primary/10 border border-primary/20">
              <p className="text-sm text-muted-foreground mb-1">{isAr ? 'متوسط السوق' : 'Market Median'}</p>
              <p className="text-2xl font-bold text-primary">{money(result.market_median, result.currency, isAr)}</p>
            </div>
            <div className="text-center p-4 rounded-lg bg-muted/50">
              <p className="text-sm text-muted-foreground mb-1">{isAr ? 'الشريحة 75' : '75th Percentile'}</p>
              <p className="text-xl font-bold">{money(result.market_75th, result.currency, isAr)}</p>
            </div>
            <div className="text-center p-4 rounded-lg bg-muted/50">
              {(() => {
                const info = underpaidLabel[result.is_underpaid ?? 'fair'] || underpaidLabel['fair'];
                const Icon = info.icon;
                return (
                  <>
                    <p className="text-sm text-muted-foreground mb-1">{isAr ? 'تقييمك' : 'Your Standing'}</p>
                    <div className={`flex items-center justify-center gap-1 text-xl font-bold ${info.color}`}>
                      <Icon className="h-5 w-5" />
                      {isAr ? info.textAr : info.text}
                    </div>
                    <p className="text-xs text-muted-foreground mt-1">
                      {isAr ? `الشريحة ${result.percentile_rank}` : `${result.percentile_rank}th percentile`}
                    </p>
                  </>
                );
              })()}
            </div>
          </motion.div>
          <p className="text-sm text-muted-foreground mt-3 text-center" data-testid="salary-range">
            {isAr ? 'النطاق الشائع: ' : 'Typical range: '}
            {money(result.market_25th, result.currency, isAr)}
            {isAr ? ' إلى ' : ' to '}
            {money(result.market_75th, result.currency, isAr)}
          </p>
          <div className="text-center"><DataFacts sample={result.sample_size} date={result.data_last_updated} isAr={isAr} /></div>
          </>
        )}
      </CardContent>
    </Card>
  );
}

function MarketRatesSection({ isAr }: { isAr: boolean }) {
  const [roleFilter, setRoleFilter] = useState('');

  const { data: rates, isLoading } = useQuery({
    queryKey: ['market-rates', roleFilter],
    queryFn: () => apiRequest<MarketRate[]>(`/salary/market-rates/${roleFilter ? `?role=${roleFilter}` : ''}`),
    enabled: roleFilter.length >= 2,
  });

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <TrendingUp className="h-5 w-5 text-primary" />
          {isAr ? 'أسعار السوق' : 'Market Rates'}
        </CardTitle>
      </CardHeader>
      <CardContent>
        <Input
          placeholder={isAr ? 'ابحث عن دور وظيفي...' : 'Search for a role...'}
          value={roleFilter}
          onChange={(e) => setRoleFilter(e.target.value)}
          className="mb-4"
        />

        {isLoading && <div className="text-center py-6 text-muted-foreground">{isAr ? 'جاري التحميل...' : 'Loading...'}</div>}

        {rates && rates.length === 0 && (
          <div className="text-center py-6 text-muted-foreground">
            {isAr ? 'لا توجد بيانات لهذا الدور' : 'No data found for this role'}
          </div>
        )}

        {rates && rates.length > 0 && (
          <div className="space-y-3">
            {rates.map((rate) => (
              <div key={rate.id} className="p-4 rounded-lg border bg-card hover:bg-accent/50 transition-colors">
                <div className="flex items-center justify-between mb-2">
                  <div>
                    <h4 className="font-medium">{rate.role}</h4>
                    <p className="text-sm text-muted-foreground">{rate.location} &middot; {rate.experience_level}</p>
                  </div>
                </div>
                {rate.insufficient_data ? (
                  <NotEnoughData sample={rate.sample_size} min={rate.min_sample_size} isAr={isAr} />
                ) : (
                <div className="grid grid-cols-4 gap-2 text-center text-sm">
                  <div>
                    <p className="text-muted-foreground text-xs">P25</p>
                    <p className="font-medium">{money(rate.percentile_25, rate.currency, isAr)}</p>
                  </div>
                  <div>
                    <p className="text-muted-foreground text-xs">P50</p>
                    <p className="font-semibold text-primary">{money(rate.percentile_50, rate.currency, isAr)}</p>
                  </div>
                  <div>
                    <p className="text-muted-foreground text-xs">P75</p>
                    <p className="font-medium">{money(rate.percentile_75, rate.currency, isAr)}</p>
                  </div>
                  <div>
                    <p className="text-muted-foreground text-xs">P90</p>
                    <p className="font-medium">{money(rate.percentile_90, rate.currency, isAr)}</p>
                  </div>
                </div>
                )}
                <DataFacts sample={rate.sample_size} date={rate.data_last_updated} isAr={isAr} />
              </div>
            ))}
          </div>
        )}

        {!roleFilter && (
          <div className="text-center py-6 text-muted-foreground">
            {isAr ? 'اكتب اسم الدور للبحث عن أسعار السوق' : 'Type a role name to search market rates'}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

export default function SalaryInsightsPage() {
  const { lang } = useTheme();
  const isAr = lang === 'ar';
  const queryClient = useQueryClient();

  const insightsQuery = useQuery({
    queryKey: ['salary-insights'],
    queryFn: () => apiRequest<SalaryInsight[]>('/salary/insights/'),
  });

  const alertsQuery = useQuery({
    queryKey: ['salary-alerts'],
    queryFn: () => apiRequest<SalaryAlert[]>('/salary/alerts/'),
  });

  const markRead = useMutation({
    mutationFn: (id: number) => apiRequest(`/salary/alerts/${id}/read/`, { method: 'POST' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['salary-alerts'] }),
  });

  const priorityColor: Record<string, string> = {
    high: 'border-destructive/30 bg-destructive/5',
    medium: 'border-warning/30 bg-warning/5',
    low: 'border-success/30 bg-success/5',
  };

  return (
    <AppShell>
      <main className="container py-8 space-y-6">
        <div>
          <h1 className="text-heading-1 flex items-center gap-2">
            <DollarSign className="h-7 w-7 text-primary" />
            {isAr ? 'رؤى الرواتب' : 'Salary Insights'}
          </h1>
          <p className="text-muted-foreground mt-1">
            {isAr ? 'قارن راتبك بالسوق واحصل على رؤى ذكية' : 'Compare your salary with the market and get smart insights'}
          </p>
        </div>

        <BenchmarkCard isAr={isAr} />

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <MarketRatesSection isAr={isAr} />

          <div className="space-y-6">
            {/* Insights */}
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <AlertTriangle className="h-5 w-5 text-warning" />
                  {isAr ? 'رؤى شخصية' : 'Personal Insights'}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <QueryState
                  query={insightsQuery}
                  compact
                  empty={
                    <div className="text-center py-6 text-muted-foreground">
                      {isAr ? 'لا توجد رؤى حالياً. قم بمقارنة راتبك أولاً.' : 'No insights yet. Run a benchmark comparison first.'}
                    </div>
                  }
                >
                  {(insights) => (
                  <div className="space-y-3">
                    {insights.map((insight) => (
                      <div key={insight.id} className={`p-3 rounded-lg border ${priorityColor[insight.priority] || ''}`}>
                        <h4 className="font-medium text-sm">{insight.title}</h4>
                        <p className="text-sm text-muted-foreground mt-1">{insight.description}</p>
                        {insight.is_actionable && (
                          <span className="inline-block mt-2 text-xs px-2 py-0.5 rounded-full bg-primary/10 text-primary">
                            {isAr ? 'قابل للتنفيذ' : 'Actionable'}
                          </span>
                        )}
                      </div>
                    ))}
                  </div>
                  )}
                </QueryState>
              </CardContent>
            </Card>

            {/* Alerts */}
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Bell className="h-5 w-5 text-primary" />
                  {isAr ? 'تنبيهات الرواتب' : 'Salary Alerts'}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <QueryState
                  query={alertsQuery}
                  compact
                  empty={
                    <div className="text-center py-6 text-muted-foreground">
                      {isAr ? 'لا توجد تنبيهات حالياً' : 'No salary alerts right now'}
                    </div>
                  }
                >
                  {(alerts) => (
                  <div className="space-y-3">
                    {alerts.map((alert) => (
                      <div
                        key={alert.id}
                        className={`p-3 rounded-lg border transition-colors ${alert.is_read ? 'opacity-60' : 'bg-accent/30'}`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <h4 className="font-medium text-sm">{alert.title}</h4>
                            <p className="text-sm text-muted-foreground mt-1">{alert.description}</p>
                          </div>
                          {!alert.is_read && (
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => markRead.mutate(alert.id)}
                              className="shrink-0"
                              aria-label={isAr ? "تعليم كمقروء" : "Mark as read"}
                            >
                              <CheckCircle2 className="h-4 w-4" />
                            </Button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                  )}
                </QueryState>
              </CardContent>
            </Card>
          </div>
        </div>
      </main>
    </AppShell>
  );
}

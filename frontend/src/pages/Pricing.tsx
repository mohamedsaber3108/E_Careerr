import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { track } from "@/lib/track";
import { Link } from "react-router-dom";
import { Check, Sparkles, Briefcase, Users, Loader2, AlertTriangle, RotateCcw } from "lucide-react";
import { Layout } from "@/components/Layout";
import { PageHeader } from "@/components/PageHeader";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { useTheme } from "@/hooks/use-theme";
import { usePageMeta } from "@/hooks/use-seo";
import { getPublicPlans, type Plan } from "@/services/pricing";
import { getCatalogue } from "@/services/catalogue";
import { CataloguePlanCard } from "@/components/pricing/CataloguePlanCard";

// C-50 (CAR-011): the quote request opens the contact form on that topic.
export const QUOTE_LINK = "/contact?topic=quote";

function limitLabel(v: number, isAr: boolean, unit: string, unitAr: string): string {
  if (!v || v <= 0) return isAr ? "غير محدود" : "Unlimited";
  return `${v} ${isAr ? unitAr : unit}`;
}

function PlanCard({ plan, isAr }: { plan: Plan; isAr: boolean }) {
  const features: string[] = [
    limitLabel(plan.job_posting_limit, isAr, "job postings", "إعلان وظيفة"),
    limitLabel(plan.candidate_search_limit, isAr, "candidate searches / mo", "بحث مرشحين شهريًا"),
    plan.ai_features_enabled
      ? (isAr ? "أدوات الذكاء الاصطناعي مفعّلة" : "AI features included")
      : (isAr ? "بدون أدوات الذكاء الاصطناعي" : "No AI features"),
  ];

  return (
    <Card className="surface-card-interactive flex flex-col">
      <CardHeader>
        <CardTitle className="text-heading-3">{plan.name}</CardTitle>
        {plan.description && <p className="text-body text-muted-foreground mt-1">{plan.description}</p>}
      </CardHeader>
      <CardContent className="flex flex-1 flex-col">
        <ul className="space-y-2 mb-6">
          {features.map((f, i) => (
            <li key={i} className="flex items-start gap-2 text-body">
              <Check className="h-4 w-4 text-success mt-0.5 shrink-0" />
              <span>{f}</span>
            </li>
          ))}
          {plan.ai_features_enabled && (
            <li className="flex items-start gap-2">
              <Badge variant="soft" className="gap-1"><Sparkles className="h-3 w-3" /> AI</Badge>
            </li>
          )}
        </ul>
        {/* No prices yet (owner decision D3/Q14): ask for a quote, never show a number. */}
        <div className="mt-auto flex flex-col gap-2">
          <Button asChild className="w-full">
            <Link
              to={QUOTE_LINK}
              aria-label={isAr ? `اطلب عرض سعر لباقة ${plan.name}` : `Request a quote for the ${plan.name} plan`}
            >
              {isAr ? "اطلب عرض سعر" : "Request a quote"}
            </Link>
          </Button>
          <Button asChild variant="outline" className="w-full">
            <Link to="/app/employer/register">{isAr ? "أنشئ حساب صاحب عمل" : "Create an employer account"}</Link>
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

export default function Pricing() {
  const { lang } = useTheme();
  const isAr = lang === "ar";
  usePageMeta(
    isAr ? "الأسعار والباقات" : "Pricing & Plans",
    isAr ? "باقات التوظيف على منصة USAM" : "USAM hiring plans and packages",
  );

  // First stage of the payment funnel; track() sends nothing unless analytics cookies are allowed.
  useEffect(() => {
    track("pricing_viewed");
  }, []);

  const { data: plans, isLoading, isError, refetch } = useQuery({
    queryKey: ["public-plans"],
    queryFn: getPublicPlans,
  });

  // Spec 07 task 12: once the owner makes catalogue plans public, they are the only thing shown.
  // Until then the page keeps its current content, so plan visibility does not change by itself.
  const catalogue = useQuery({ queryKey: ["public-catalogue"], queryFn: () => getCatalogue(), retry: false });
  if (catalogue.data && catalogue.data.length > 0) {
    return (
      <Layout>
        <div className="container py-12">
          <PageHeader title={isAr ? "الأسعار والباقات" : "Pricing & Plans"} subtitle="" />
          {(["individual", "employer"] as const).map((aud) => {
            const list = catalogue.data.filter((p) => p.audience === aud);
            if (list.length === 0) return null;
            return (
              <section key={aud} aria-labelledby={`aud-${aud}`} className="mt-8">
                <h2 id={`aud-${aud}`} className="text-heading-2 mb-4">
                  {aud === "individual" ? (isAr ? "للباحثين عن عمل" : "For job seekers") : (isAr ? "لأصحاب العمل" : "For employers")}
                </h2>
                <div className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
                  {list.map((p) => (
                    <CataloguePlanCard key={p.slug} plan={p} quoteTo={QUOTE_LINK}
                      buyTo={aud === "employer" ? "/app/employer/billing" : "/app/billing"} />
                  ))}
                </div>
              </section>
            );
          })}
        </div>
      </Layout>
    );
  }

  return (
    <Layout>
      <div className="container py-12">
        <PageHeader
          title={isAr ? "باقات التوظيف" : "Hiring Plans"}
          subtitle={
            isAr
              ? "اختر الباقة المناسبة لاحتياجات شركتك. الأسعار حسب كل شركة: اطلب عرض سعر وسيرد فريقنا."
              : "Choose the plan that fits your hiring needs. Prices are set per company: request a quote and our team will reply."
          }
        />

        {isLoading && (
          <div className="flex items-center justify-center py-24" role="status" aria-live="polite">
            <Loader2 className="h-8 w-8 animate-spin text-primary" />
            <span className="sr-only">{isAr ? "جاري التحميل" : "Loading"}</span>
          </div>
        )}

        {isError && (
          <div className="flex flex-col items-center justify-center py-24 text-center">
            <div className="rounded-full bg-destructive/10 p-3 mb-4">
              <AlertTriangle className="h-6 w-6 text-destructive" />
            </div>
            <h2 className="text-heading-3 mb-1">{isAr ? "تعذّر تحميل الباقات" : "Couldn't load plans"}</h2>
            <Button onClick={() => refetch()} className="gap-2 mt-2">
              <RotateCcw className="h-4 w-4" /> {isAr ? "إعادة المحاولة" : "Try again"}
            </Button>
          </div>
        )}

        {!isLoading && !isError && plans && plans.length === 0 && (
          <div className="surface-card p-12 text-center max-w-lg mx-auto">
            <Briefcase className="h-10 w-10 text-muted-foreground mx-auto mb-4" />
            <h2 className="text-heading-3 mb-2">{isAr ? "الباقات قيد الإعداد" : "Plans coming into place"}</h2>
            <p className="text-body text-muted-foreground mb-4">
              {isAr
                ? "تواصل مع فريقنا لإعداد باقة مخصصة لشركتك."
                : "Talk to our team to set up a plan tailored to your company."}
            </p>
            <Button asChild><Link to={QUOTE_LINK}>{isAr ? "اطلب عرض سعر" : "Request a quote"}</Link></Button>
          </div>
        )}

        {!isLoading && !isError && plans && plans.length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6 mt-8">
            {plans.map((p) => (
              <PlanCard key={p.uuid} plan={p} isAr={isAr} />
            ))}
          </div>
        )}

        {/* Candidate note */}
        <div className="surface-card mt-10 p-6 flex items-start gap-4 max-w-3xl mx-auto">
          <div className="rounded-lg bg-primary-muted p-2.5">
            <Users className="h-5 w-5 text-primary" />
          </div>
          <div>
            <p className="text-body font-medium">{isAr ? "للباحثين عن عمل" : "For job seekers"}</p>
            <p className="text-body text-muted-foreground">
              {isAr
                ? "البحث عن الوظائف والتقديم المباشر ومساعد رشيد المهني — مجانًا."
                : "Job search, direct apply, and the Rasheed career assistant are free."}
            </p>
          </div>
        </div>
      </div>
    </Layout>
  );
}

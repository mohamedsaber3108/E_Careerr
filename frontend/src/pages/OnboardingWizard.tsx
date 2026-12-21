/**
 * First-login wizard (spec 08 task 1): CV -> skills -> goals -> instant report.
 * Server flag "onboarding_wizard" decides whether it is available; every
 * number and job shown comes from the backend, nothing is invented here.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { clearGoal, goalPath, readGoalParam, readStoredGoal, type Goal } from "@/lib/goal-handoff";
import { AppShell } from "@/components/shells/AppShell";
import { PageHeader } from "@/components/PageHeader";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useTheme } from "@/hooks/use-theme";
import { ApiError } from "@/services/client";
import { profileApi } from "@/services/profile";
import {
  onboardingWizard,
  type OnboardingReport,
  type WizardState,
  type WizardStep,
} from "@/services/onboardingWizard";
import { track } from "@/lib/track";
import { useStruggleWatch } from "@/lib/struggle";
// Named imports: the build ships only this block of each language file.
import { onboardingWizard as enBlock } from "@/i18n/en.json";
import { onboardingWizard as arBlock } from "@/i18n/ar.json";

type Strings = typeof enBlock;

const STEPS: WizardStep[] = ["cv_upload", "skills", "goals", "report"];
const POLL_MS = 2000;
const POLL_MAX = 15;

function fmt(text: string, vars: Record<string, string | number>): string {
  return text.replace(/\{\{(\w+)\}\}/g, (_, k: string) => String(vars[k] ?? ""));
}

function isHttpUrl(value: string): boolean {
  return /^https?:\/\/\S+$/i.test(value);
}

export default function OnboardingWizard() {
  const { lang } = useTheme();
  const t: Strings = (lang === "ar" ? arBlock : enBlock);
  const [index, setIndex] = useState(0);
  const [state, setState] = useState<WizardState | null>(null);
  const [off, setOff] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [parsing, setParsing] = useState(false);
  const [role, setRole] = useState("");
  const [country, setCountry] = useState("");
  const [salary, setSalary] = useState("");
  const [remote, setRemote] = useState(true);
  const [portfolio, setPortfolio] = useState("");
  const [report, setReport] = useState<OnboardingReport | null>(null);
  const [reportFailed, setReportFailed] = useState(false);
  const alive = useRef(true);
  // Spec 11 R5: Rashid offers help when a form step takes long. The report is a result to read, not a form step.
  const formStep = STEPS[index] && STEPS[index] !== "report" ? `onboarding/${STEPS[index]}` : null;
  useStruggleWatch(formStep);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const load = useCallback(async (): Promise<WizardState | null> => {
    try {
      const s = await onboardingWizard.getState();
      if (!alive.current) return null;
      setState(s);
      setLoadError(false);
      return s;
    } catch (e) {
      if (!alive.current) return null;
      if (e instanceof ApiError && e.status === 403) setOff(true);
      else setLoadError(true);
      return null;
    } finally {
      if (alive.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load().then((s) => {
      if (!s) return;
      setRole(s.goals.role);
      setCountry(s.goals.country);
      setSalary(s.goals.salary_min != null ? String(s.goals.salary_min) : "");
      setRemote(s.goals.open_to_remote);
      setPortfolio(s.goals.portfolio_url);
    });
  }, [load]);

  const complete = useCallback(async (step: WizardStep) => {
    try {
      await onboardingWizard.markStep(step);
    } catch {
      // the step is saved again on the next action
    }
    track("onboarding_step_completed", { step, total_steps: STEPS.length });
  }, []);

  const advance = useCallback(
    async (step: WizardStep) => {
      await complete(step);
      setMessage("");
      setIndex((i) => Math.min(i + 1, STEPS.length - 1));
    },
    [complete],
  );

  const onFile = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    setMessage("");
    try {
      await profileApi.uploadCV(file);
      setParsing(true);
      for (let n = 0; n < POLL_MAX && alive.current; n += 1) {
        const s = await load();
        const status = s?.cv.parse_status;
        if (status === "done" || status === "failed") {
          if (status === "failed") setMessage(t.cvFailed);
          break;
        }
        await new Promise((r) => setTimeout(r, POLL_MS));
      }
    } catch {
      setMessage(t.cvFailed);
    } finally {
      if (alive.current) {
        setParsing(false);
        setBusy(false);
      }
    }
  };

  const submitGoals = async () => {
    const roleTrim = role.trim();
    if (!roleTrim) {
      setMessage(t.roleRequired);
      return;
    }
    if (portfolio.trim() && !isHttpUrl(portfolio.trim())) {
      setMessage(t.portfolioInvalid);
      return;
    }
    setBusy(true);
    try {
      await onboardingWizard.saveGoals({
        role: roleTrim,
        country: country.trim(),
        salary_min: salary.trim() ? Number(salary) : null,
        open_to_remote: remote,
        portfolio_url: portfolio.trim(),
      });
      await advance("goals");
    } catch {
      setMessage(t.saveFailed);
    } finally {
      if (alive.current) setBusy(false);
    }
  };

  const loadReport = useCallback(async () => {
    setReportFailed(false);
    try {
      const r = await onboardingWizard.getReport();
      if (!alive.current) return;
      setReport(r);
      void complete("report");
    } catch {
      if (alive.current) setReportFailed(true);
    }
  }, [complete]);

  useEffect(() => {
    if (STEPS[index] === "report" && !report) void loadReport();
  }, [index, report, loadReport]);

  // Portal hand-off (FE-20): allowlisted goal only, mapped to a fixed internal path.
  const { search } = useLocation();
  const goal = readGoalParam(search) ?? readStoredGoal();
  const goalLabels: Record<Goal, string> = {
    search: t.goalSearch,
    cv: t.goalCv,
    interview: t.goalInterview,
    alerts: t.goalAlerts,
  };

  const labels = [t.stepCv, t.stepSkills, t.stepGoals, t.stepReport];
  const cvStatus = state?.cv.parse_status;

  const strengthText = (s: { kind: string; label: string }) => {
    if (s.kind === "skills") return fmt(t.strengthSkills, { value: s.label });
    if (s.kind === "experience") return fmt(t.strengthExperience, { value: s.label });
    return fmt(t.strengthSection, { value: s.label.replace(/_/g, " ") });
  };

  return (
    <AppShell>
      <PageHeader title={t.title} subtitle={t.subtitle} />
      {goal && (
        <p className="mx-auto mb-4 w-full max-w-2xl">
          <Link to={goalPath(goal)} onClick={clearGoal} className="font-medium text-primary">
            {fmt(t.goalContinue, { page: goalLabels[goal] })}
          </Link>
        </p>
      )}
      {off ? (
        <p role="status">{t.flagOff}</p>
      ) : loading ? (
        <p role="status" className="text-muted-foreground">{t.loading}</p>
      ) : loadError ? (
        <div className="mx-auto max-w-2xl space-y-3">
          <p role="alert" className="text-destructive">{t.loadStateFailed}</p>
          <Button
            variant="outline"
            onClick={() => {
              setLoading(true);
              void load().then((s) => {
                if (!s) return;
                setRole(s.goals.role);
                setCountry(s.goals.country);
                setSalary(s.goals.salary_min != null ? String(s.goals.salary_min) : "");
                setRemote(s.goals.open_to_remote);
                setPortfolio(s.goals.portfolio_url);
              });
            }}
          >
            {t.retry}
          </Button>
        </div>
      ) : (
        <div className="mx-auto w-full min-w-0 max-w-2xl space-y-6">
          <nav aria-label={fmt(t.stepOf, { n: index + 1, total: STEPS.length })}>
            <ol className="flex flex-wrap gap-2 text-caption">
              {labels.map((label, i) => (
                <li
                  key={label}
                  aria-current={i === index ? "step" : undefined}
                  className={i === index ? "font-semibold text-primary" : "text-muted-foreground"}
                >
                  {i + 1}. {label}
                </li>
              ))}
            </ol>
          </nav>

          {message && (
            <p role="alert" className="text-destructive">
              {message}
            </p>
          )}

          {STEPS[index] === "cv_upload" && (
            <section className="space-y-4">
              <h2 className="text-heading-3 font-semibold">{t.cvTitle}</h2>
              <p className="text-muted-foreground">{t.cvHelp}</p>
              <Label htmlFor="wizard-cv">{t.cvUpload}</Label>
              <Input
                id="wizard-cv"
                type="file"
                accept=".pdf,.doc,.docx"
                disabled={busy}
                onChange={(e) => void onFile(e.target.files?.[0])}
              />
              {busy && !parsing && <p role="status">{t.cvUploading}</p>}
              {parsing && <p role="status">{t.cvParsing}</p>}
              {!busy && cvStatus === "done" && <p role="status">{t.cvDone}</p>}
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => void advance("cv_upload")} disabled={busy}>
                  {cvStatus === "done" ? t.next : t.cvSkip}
                </Button>
              </div>
            </section>
          )}

          {STEPS[index] === "skills" && (
            <section className="space-y-4">
              <h2 className="text-heading-3 font-semibold">{t.skillsTitle}</h2>
              {state && state.skills.length > 0 ? (
                <ul className="flex flex-wrap gap-2">
                  {state.skills.map((s) => (
                    <li key={s} className="rounded-md border px-2 py-1 text-caption">
                      {s}
                    </li>
                  ))}
                </ul>
              ) : (
                <p>{t.skillsEmpty}</p>
              )}
              <p className="text-caption text-muted-foreground">{t.skillsHelp}</p>
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" onClick={() => setIndex(0)}>
                  {t.back}
                </Button>
                <Button onClick={() => void advance("skills")}>{t.next}</Button>
              </div>
            </section>
          )}

          {STEPS[index] === "goals" && (
            <section className="space-y-4">
              <h2 className="text-heading-3 font-semibold">{t.goalsTitle}</h2>
              <div className="space-y-1">
                <Label htmlFor="wizard-role">{t.role}</Label>
                <Input id="wizard-role" value={role} maxLength={200} onChange={(e) => setRole(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="wizard-country">{t.country}</Label>
                <Input id="wizard-country" value={country} maxLength={100} onChange={(e) => setCountry(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="wizard-salary">{t.salary}</Label>
                <Input
                  id="wizard-salary"
                  type="number"
                  inputMode="numeric"
                  min={0}
                  value={salary}
                  onChange={(e) => setSalary(e.target.value)}
                />
              </div>
              <div className="flex items-center gap-2">
                <input
                  id="wizard-remote"
                  type="checkbox"
                  checked={remote}
                  onChange={(e) => setRemote(e.target.checked)}
                />
                <Label htmlFor="wizard-remote">{t.remote}</Label>
              </div>
              <div className="space-y-1">
                <Label htmlFor="wizard-portfolio">{t.portfolio}</Label>
                <Input
                  id="wizard-portfolio"
                  type="url"
                  dir="ltr"
                  value={portfolio}
                  onChange={(e) => setPortfolio(e.target.value)}
                />
              </div>
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" onClick={() => setIndex(1)} disabled={busy}>
                  {t.back}
                </Button>
                <Button onClick={() => void submitGoals()} disabled={busy}>
                  {t.finish}
                </Button>
              </div>
            </section>
          )}

          {STEPS[index] === "report" && (
            <section className="space-y-6">
              <h2 className="text-heading-3 font-semibold">{t.reportTitle}</h2>
              {reportFailed && (
                <div className="space-y-2">
                  <p role="alert">{t.loadFailed}</p>
                  <Button onClick={() => void loadReport()}>{t.retry}</Button>
                </div>
              )}
              {report && (
                <>
                  <p>
                    {t.completeness}: <strong>{report.completeness.score ?? "-"}%</strong>
                  </p>
                  <div>
                    <h3 className="font-semibold">{t.strengths}</h3>
                    {report.strengths.length ? (
                      <ul className="list-disc ps-5">
                        {report.strengths.map((s) => (
                          <li key={`${s.kind}-${s.label}`}>{strengthText(s)}</li>
                        ))}
                      </ul>
                    ) : (
                      <p>{t.strengthsEmpty}</p>
                    )}
                  </div>
                  <div>
                    <h3 className="font-semibold">{t.gaps}</h3>
                    {report.gaps.profile_fields.length + report.gaps.skills.length === 0 && <p>{t.gapsEmpty}</p>}
                    {report.gaps.profile_fields.length > 0 && (
                      <p>
                        {t.missingFields}: {report.gaps.profile_fields.join(", ")}
                      </p>
                    )}
                    {report.gaps.skills.length > 0 && (
                      <p>
                        {t.missingSkills}: {report.gaps.skills.join(", ")}
                      </p>
                    )}
                  </div>
                  <div>
                    <h3 className="font-semibold">{t.jobs}</h3>
                    {report.jobs.length === 0 ? (
                      <p>{t.jobsEmpty}</p>
                    ) : (
                      <ul className="space-y-3">
                        {report.jobs.map((j) => (
                          <li key={j.job_id} className="min-w-0 break-words rounded-md border p-3">
                            <Link to={`/app/jobs/${j.job_id}`} className="font-medium">
                              {j.job_title}
                            </Link>
                            <p className="text-caption text-muted-foreground">
                              {j.company_name}
                              {j.location ? ` - ${j.location}` : ""}
                            </p>
                            {j.match_reasons.length > 0 && (
                              <p className="text-caption">{fmt(t.reasons, { value: j.match_reasons.join(", ") })}</p>
                            )}
                            <a
                              href={j.apply_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="text-primary"
                            >
                              {t.apply}
                            </a>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </>
              )}
            </section>
          )}
        </div>
      )}
    </AppShell>
  );
}

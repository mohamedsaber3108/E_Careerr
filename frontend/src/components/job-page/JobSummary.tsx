import { Sparkles } from "lucide-react";
import { copyFor } from "./copy";

interface Props {
  summary?: { text: string; is_ai: boolean } | null;
  isAr: boolean;
}

/** "What you'll actually do". Shown only when a cached AI summary exists, always labelled as AI. */
export function JobSummary({ summary, isAr }: Props) {
  const t = copyFor(isAr);
  if (!summary?.text) return null;
  const lines = summary.text
    .split("\n")
    .map((l) => l.replace(/^[-*•]\s*/, "").trim())
    .filter(Boolean);
  return (
    <section aria-labelledby="job-summary-title" className="rounded-xl border p-5 space-y-3">
      <h2 id="job-summary-title" className="text-heading-3">{t.summaryTitle}</h2>
      <ul className="list-disc ps-5 space-y-1 text-body">
        {lines.map((l, i) => <li key={i}>{l}</li>)}
      </ul>
      <p className="flex items-center gap-1.5 text-caption text-muted-foreground">
        <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
        {t.summaryAiLabel}
      </p>
    </section>
  );
}

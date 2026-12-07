import { FileText, Sparkles } from "lucide-react";
import { copyFor } from "./copy";

interface Props {
  summary?: { text: string; is_ai: boolean } | null;
  /** The original posting text: used for a plain, labelled excerpt when no AI summary exists. */
  description?: string | null;
  isAr: boolean;
}

const EXCERPT_CHARS = 280;

/** First sentences of the original text, cut on a word boundary. Never rewritten or invented. */
export function plainExcerpt(text: string | null | undefined, max = EXCERPT_CHARS): string {
  const clean = (text ?? "").replace(/\s+/g, " ").trim();
  if (clean.length <= max) return clean;
  const cut = clean.slice(0, max);
  const space = cut.lastIndexOf(" ");
  return `${(space > max * 0.6 ? cut.slice(0, space) : cut).trimEnd()}…`;
}

/**
 * "What you'll actually do". The cached AI summary when it exists, always labelled as AI.
 * With no AI summary (AI off, or not generated yet) a plain excerpt of the original text, labelled as such.
 */
export function JobSummary({ summary, description, isAr }: Props) {
  const t = copyFor(isAr);
  // Only a summary the API marks as AI is labelled as AI; anything else falls back to the plain excerpt.
  if (summary?.text && summary.is_ai === true) {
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
  const excerpt = plainExcerpt(description);
  if (!excerpt) return null;
  return (
    <section aria-labelledby="job-summary-title" className="rounded-xl border p-5 space-y-3" data-testid="job-excerpt">
      <h2 id="job-summary-title" className="text-heading-3">{t.excerptTitle}</h2>
      <p className="text-body break-words">{excerpt}</p>
      <p className="flex items-center gap-1.5 text-caption text-muted-foreground">
        <FileText className="h-3.5 w-3.5" aria-hidden="true" />
        {t.excerptLabel}
      </p>
    </section>
  );
}

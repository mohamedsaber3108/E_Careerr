import { AlertCircle } from "lucide-react";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { APPLY_URL_ERROR_CODES, type ApplyUrlErrorCode } from "@/lib/apply-method-errors";

export type ApplyMethod = "quick" | "external";
export type ApplyUrlStatus = "not_needed" | "pending" | "verified" | "failed";

interface Props {
  isAr: boolean;
  method: ApplyMethod;
  url: string;
  /** Error code from the server or the form check, shown in the employer's language. */
  errorCode?: ApplyUrlErrorCode | null;
  status?: ApplyUrlStatus;
  onMethod: (m: ApplyMethod) => void;
  onUrl: (v: string) => void;
}

/** How candidates apply to this posting: quick apply on E-Career, or the company's own verified page. */
export function ApplyMethodSection({ isAr, method, url, errorCode, status, onMethod, onUrl }: Props) {
  const t = (isAr ? ar : en).postingApply;
  const d = t as unknown as Record<string, string>;
  const errors = t.errors as Record<string, string>;
  const known = errorCode && (APPLY_URL_ERROR_CODES as readonly string[]).includes(errorCode);
  return (
    <div dir={isAr ? "rtl" : "ltr"} data-testid="apply-method-section">
      <h2 className="text-lg font-semibold text-foreground mb-4">{d.title}</h2>
      <fieldset className="space-y-3">
        <legend className="sr-only">{d.title}</legend>
        {(["quick", "external"] as const).map((m) => (
          <label key={m} className="flex items-start gap-2 text-sm">
            <input type="radio" name="apply-method" className="mt-1" checked={method === m} onChange={() => onMethod(m)} />
            <span>
              <span className="font-medium">{m === "quick" ? d.quickTitle : d.externalTitle}</span>
              <span className="block text-muted-foreground">{m === "quick" ? d.quickHelp : d.externalHelp}</span>
            </span>
          </label>
        ))}
      </fieldset>

      {method === "external" && (
        <div className="mt-4">
          <label htmlFor="apply-url" className="block text-sm font-medium text-foreground mb-1">{d.urlLabel}</label>
          <input
            id="apply-url"
            type="url"
            value={url}
            onChange={(e) => onUrl(e.target.value)}
            placeholder="https://your-company.com/careers/apply/..."
            className={`w-full px-4 py-3 border rounded-lg focus:ring-2 focus:ring-ring focus:border-transparent ${
              known ? "border-destructive" : "border-input"
            }`}
          />
          {known && (
            <p role="alert" className="text-destructive text-sm mt-1">{errors[errorCode as string]}</p>
          )}
          <p className="text-sm text-muted-foreground mt-1">
            <AlertCircle className="w-4 h-4 inline me-1" aria-hidden />
            {d.urlHelp}
          </p>
          {status && status !== "not_needed" && (
            <p data-testid="apply-url-status" className="text-sm mt-2">{d[`status_${status}`]}</p>
          )}
        </div>
      )}
    </div>
  );
}

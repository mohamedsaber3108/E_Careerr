import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Copy, ExternalLink, Loader2, Puzzle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { apiRequest } from "@/services/client";
import { logApplyClick } from "@/services/jobs";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

/** What the review step needs to know about the job. */
export interface ApplyReviewJob {
  slug: string;
  uuid: string;
  title?: string;
  /** Verified employer URL (apply-url.ts applyHref). */
  href: string;
}

export interface ReviewCv {
  uuid: string;
  title: string;
}

/** The browser extension marks the page when it is installed (browser-extension/content-site.js). */
export function isExtensionInstalled(): boolean {
  return typeof document !== "undefined" && document.documentElement.dataset.ecareerExtension === "1";
}

const INSTALL_URL = (import.meta.env.VITE_EXTENSION_INSTALL_URL as string | undefined) || "";

interface Props {
  open: boolean;
  onClose: () => void;
  job: ApplyReviewJob;
  cvs: ReviewCv[];
  isAr: boolean;
}

/**
 * Spec 06 req 3.2, "review, then open, then pre-fill, then you submit, then it is tracked".
 * The platform never submits for the user. The cover letter is a draft the user edits and copies.
 */
export function ApplyReviewDialog({ open, onClose, job, cvs, isAr }: Props) {
  const d = (isAr ? ar : en).applyReview as Record<string, string>;
  const [cvId, setCvId] = useState(cvs[0]?.uuid ?? "");
  const [letter, setLetter] = useState("");
  const [copied, setCopied] = useState(false);
  const installed = isExtensionInstalled();

  const draft = useMutation({
    mutationFn: () => apiRequest<{ content?: string; data?: { content?: string } }>(
      `/career/cover-letter/${job.uuid}/`, { method: "POST", body: {} }),
    onSuccess: (res) => setLetter(res?.content ?? res?.data?.content ?? ""),
  });

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(letter);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  const openEmployer = () => {
    // Opened first, inside the click, so the browser does not block the new tab.
    window.open(job.href, "_blank", "noopener,noreferrer");
    logApplyClick(job.slug, installed ? "assisted" : "external", cvId || undefined).catch(() => {});
    onClose();
  };

  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent dir={isAr ? "rtl" : "ltr"} className="max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{d.title}</DialogTitle>
          <DialogDescription>{d.intro}</DialogDescription>
        </DialogHeader>

        <fieldset className="space-y-2">
          <legend className="font-medium">{d.cvTitle}</legend>
          {cvs.map((cv) => (
            <label key={cv.uuid} className="flex items-center gap-2 text-sm">
              <input type="radio" name="apply-cv" checked={cvId === cv.uuid} onChange={() => setCvId(cv.uuid)} />
              {cv.title}
            </label>
          ))}
        </fieldset>

        <div className="space-y-2">
          <p className="font-medium">{d.letterTitle}</p>
          {!letter && (
            <Button variant="outline" size="sm" onClick={() => draft.mutate()} disabled={draft.isPending}>
              {draft.isPending && <Loader2 className="me-2 h-4 w-4 animate-spin" aria-hidden />}
              {draft.isPending ? d.letterBusy : d.letterMake}
            </Button>
          )}
          {draft.isError && <p role="alert" className="text-sm text-destructive">{d.letterError}</p>}
          {letter && (
            <>
              <p className="text-xs text-muted-foreground">{d.letterDraft}</p>
              <Textarea aria-label={d.letterTitle} rows={8} value={letter}
                onChange={(e) => { setLetter(e.target.value); setCopied(false); }} />
              <Button variant="outline" size="sm" onClick={copy}>
                <Copy className="me-2 h-4 w-4" aria-hidden />{copied ? d.copied : d.copy}
              </Button>
            </>
          )}
        </div>

        <p className="flex items-start gap-2 text-sm text-muted-foreground" data-testid="apply-extension-note">
          <Puzzle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
          {installed ? (
            d.extensionOn
          ) : (
            <span>
              {d.extensionOff}{" "}
              {INSTALL_URL && (
                <a href={INSTALL_URL} target="_blank" rel="noopener noreferrer" className="underline">{d.install}</a>
              )}
            </span>
          )}
        </p>
        <p className="text-xs text-muted-foreground">{d.youSubmit}</p>

        <DialogFooter>
          <Button variant="outline" onClick={onClose}>{d.cancel}</Button>
          <Button onClick={openEmployer}>
            {d.open}<ExternalLink className="ms-2 h-4 w-4" aria-hidden />
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

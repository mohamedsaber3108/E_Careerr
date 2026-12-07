import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { ApiError } from "@/services/client";
import { createSourceFromUrl, proposeSource, type SourceProposal } from "@/services/adminSources";
import { useIsAr } from "./common";

/** Paste an employer careers URL, review what was detected and a preview, then create a paused source. */
export interface WizardInit {
  url: string;
  name: string;
  proposal?: string;
}

export default function SourcesAddFromUrl({ onClose, initial }: { onClose: () => void; initial?: WizardInit }) {
  const isAr = useIsAr();
  const t = (isAr ? ar : en).adminSourceWizard;
  const qc = useQueryClient();
  const [url, setUrl] = useState(initial?.url ?? "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [p, setP] = useState<SourceProposal | null>(null);
  const [name, setName] = useState("");
  const [note, setNote] = useState("");
  const [reason, setReason] = useState("");
  const [done, setDone] = useState(false);

  const fail = (e: unknown) => {
    const code = e instanceof ApiError ? ((e.data as { errors?: { code?: string } } | undefined)?.errors?.code ?? "") : "";
    const map = t.errors as Record<string, string>;
    setErr(map[code] ?? t.errors.generic);
  };

  const check = async () => {
    setBusy(true); setErr(""); setP(null);
    try {
      const r = await proposeSource(url.trim());
      setP(r); setName(initial?.name || r.suggested_name);
    } catch (e) { fail(e); } finally { setBusy(false); }
  };
  const create = async () => {
    if (!p) return;
    setBusy(true); setErr("");
    try {
      await createSourceFromUrl({ url: p.url, name, platform: p.platform, slug: p.slug, compliance_note: note, reason, proposal: initial?.proposal });
      setDone(true);
      qc.invalidateQueries({ queryKey: ["admin", "scraping"] });
    } catch (e) { fail(e); } finally { setBusy(false); }
  };

  return (
    <div className="space-y-3 rounded-lg border p-4" aria-label={t.title}>
      <div className="flex items-center justify-between">
        <h3 className="font-medium">{t.title}</h3>
        <Button size="sm" variant="ghost" onClick={onClose}>×</Button>
      </div>
      {done ? (
        <p role="status" className="text-sm">{t.created}</p>
      ) : (
        <>
          <div className="flex gap-2">
            <Input aria-label={t.urlLabel} dir="ltr" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://" />
            <Button onClick={check} disabled={busy || !url.trim()}>{busy && !p ? t.checking : t.check}</Button>
          </div>
          {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
          {p && (
            <div className="space-y-3">
              {p.platform ? (
                <div className="text-sm space-y-1">
                  <p>{t.platform}: <b dir="ltr">{p.platform}</b> · <span dir="ltr">{p.slug}</span></p>
                  <p>{t.board}: <span dir="ltr" className="break-all">{p.board_url}</span></p>
                </div>
              ) : (
                <p className="text-sm text-muted-foreground">{t.noPlatform}</p>
              )}
              {p.jsonld_postings > 0 && <p className="text-sm">{t.jsonld}: {p.jsonld_postings}</p>}
              <div>
                <h4 className="text-sm font-medium">{t.preview} ({p.preview_total} {t.total})</h4>
                {p.preview.length === 0 ? (
                  <p className="text-sm text-muted-foreground">{t.previewEmpty}</p>
                ) : (
                  <ul className="text-sm space-y-1" data-testid="wizard-preview">
                    {p.preview.map((j, i) => <li key={i}>{j.title}{j.location ? ` · ${j.location}` : ""}</li>)}
                  </ul>
                )}
              </div>
              <label className="block text-sm">{t.name}
                <Input value={name} onChange={(e) => setName(e.target.value)} />
              </label>
              <label className="block text-sm">{t.note}
                <Input value={note} onChange={(e) => setNote(e.target.value)} />
              </label>
              <label className="block text-sm">{t.reason}
                <Input value={reason} onChange={(e) => setReason(e.target.value)} />
              </label>
              <Button onClick={create} disabled={busy || !note.trim() || !reason.trim() || !name.trim()}>{t.create}</Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}

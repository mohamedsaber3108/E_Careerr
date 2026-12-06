import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/services/client";
import { EVIDENCE_ACCEPT, MAX_EVIDENCE_BYTES, getMyStudentVerification, submitStudentVerification } from "@/services/student";

const TYPES = ["application/pdf", "image/jpeg", "image/png"];

/** Student discount request: institution and proof (PDF, JPG or PNG, 5 MB). Shows nothing while the promotions switch is off. */
export function StudentVerificationForm() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["student-verification"], queryFn: getMyStudentVerification, retry: false });
  const [institution, setInstitution] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const send = useMutation({
    mutationFn: () => submitStudentVerification(institution.trim(), file as File),
    onSuccess: () => { setInstitution(""); setFile(null); setProblem(null); qc.invalidateQueries({ queryKey: ["student-verification"] }); },
    onError: (e) => {
      const reason = e instanceof ApiError ? (e.data as { errors?: { reason?: string } } | null)?.errors?.reason : undefined;
      const known = ["file_too_large", "unsupported_type", "empty_file", "already_pending", "already_verified", "institution_required"];
      setProblem(t(`studentVerification.error.${reason && known.includes(reason) ? reason : "generic"}`));
    },
  });

  if (!q.data) return null; // off, or not reachable: show nothing
  const v = q.data.verification;
  if (q.data.verified) return <p role="status" className="surface-card mb-6 p-4 text-body">{t("studentVerification.verified")}</p>;
  if (v?.status === "pending") return <p role="status" className="surface-card mb-6 p-4 text-body">{t("studentVerification.pending")}</p>;

  const pick = (f: File | null) => {
    setProblem(null);
    if (f && f.size > MAX_EVIDENCE_BYTES) { setFile(null); setProblem(t("studentVerification.error.file_too_large")); return; }
    if (f && !TYPES.includes(f.type)) { setFile(null); setProblem(t("studentVerification.error.unsupported_type")); return; }
    setFile(f);
  };
  const ready = institution.trim().length > 0 && file !== null && !send.isPending;
  return (
    <section aria-labelledby="student-h" className="surface-card mb-6 p-6" data-testid="student-form">
      <h2 id="student-h" className="section-heading mb-1">{t("studentVerification.title")}</h2>
      <p className="mb-4 text-body text-muted-foreground">{t("studentVerification.help")}</p>
      {v?.status === "rejected" && (
        <p role="status" className="mb-3 text-body text-destructive">
          {t("studentVerification.rejected")}{v.note ? ` ${v.note}` : ""}
        </p>
      )}
      <form className="flex flex-col gap-3 sm:max-w-md" onSubmit={(e) => { e.preventDefault(); if (ready) send.mutate(); }}>
        <label className="flex flex-col gap-1 text-body">
          {t("studentVerification.institution")}
          <Input value={institution} maxLength={200} onChange={(e) => setInstitution(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-body">
          {t("studentVerification.proof")}
          <input ref={input} type="file" accept={EVIDENCE_ACCEPT} className="text-caption"
            onChange={(e) => pick(e.target.files?.[0] ?? null)} />
          <span className="text-caption text-muted-foreground">{t("studentVerification.limits")}</span>
        </label>
        {problem && <p role="alert" className="text-body text-destructive">{problem}</p>}
        <Button type="submit" disabled={!ready} className="gap-2 self-start">
          {send.isPending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
          {t("studentVerification.submit")}
        </Button>
      </form>
    </section>
  );
}

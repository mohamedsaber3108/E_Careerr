import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { Copy, Share2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/services/client";
import { claimReferral, getMyReferral } from "@/services/promotions";

const REASONS = ["unknown", "self_referral", "already_referred", "not_a_new_account", "referrer_cap_reached", "program_off"];

/** My referral code and link with copy and share, my counts, and a box to enter a friend's code. Hidden while the program or switch is off. */
export function ReferralPanel() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [params] = useSearchParams();
  const q = useQuery({ queryKey: ["my-referral"], queryFn: getMyReferral, retry: false });
  const [code, setCode] = useState(params.get("ref") ?? "");
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const claim = useMutation({
    mutationFn: () => claimReferral(code.trim()),
    onSuccess: () => { setNote({ ok: true, text: t("promotionsUi.claimed") }); qc.invalidateQueries({ queryKey: ["my-referral"] }); },
    onError: (e) => {
      const reason = e instanceof ApiError ? (e.data as { errors?: { reason?: string } } | null)?.errors?.reason : undefined;
      setNote({ ok: false, text: t(`promotionsUi.claimError.${reason && REASONS.includes(reason) ? reason : "generic"}`) });
    },
  });
  const d = q.data;
  if (!d || !d.enabled || !d.code) return null;
  const link = `${window.location.origin}/login?ref=${encodeURIComponent(d.code)}`;
  const copy = async (text: string) => {
    try { await navigator.clipboard.writeText(text); setNote({ ok: true, text: t("promotionsUi.copied") }); }
    catch { setNote({ ok: false, text: t("promotionsUi.copyFailed") }); }
  };
  const share = async () => {
    if (typeof navigator.share === "function") {
      try { await navigator.share({ title: t("promotionsUi.shareTitle"), text: t("promotionsUi.shareText"), url: link }); } catch { /* cancelled */ }
    } else {
      await copy(link);
    }
  };
  return (
    <div className="space-y-6" data-testid="referral-panel">
      <section className="surface-card p-6" aria-labelledby="ref-mine">
        <h2 id="ref-mine" className="section-heading mb-1">{t("promotionsUi.myCode")}</h2>
        <p className="mb-3 text-body text-muted-foreground">
          {t(d.both_sides ? "promotionsUi.rewardBoth" : "promotionsUi.rewardYou", { months: d.reward_months })}
        </p>
        <p className="font-mono-data text-heading-3" dir="ltr" data-testid="ref-code">{d.code}</p>
        <p className="mb-3 break-all text-caption text-muted-foreground" dir="ltr">{link}</p>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" className="gap-2" onClick={() => copy(d.code!)}><Copy className="h-4 w-4" aria-hidden />{t("promotionsUi.copyCode")}</Button>
          <Button variant="outline" className="gap-2" onClick={() => copy(link)}><Copy className="h-4 w-4" aria-hidden />{t("promotionsUi.copyLink")}</Button>
          <Button className="gap-2" onClick={share}><Share2 className="h-4 w-4" aria-hidden />{t("promotionsUi.share")}</Button>
        </div>
        <dl className="mt-4 grid grid-cols-3 gap-3 text-body" data-testid="ref-stats">
          <div><dt className="text-caption text-muted-foreground">{t("promotionsUi.invited")}</dt><dd>{d.invited ?? 0}</dd></div>
          <div><dt className="text-caption text-muted-foreground">{t("promotionsUi.rewarded")}</dt><dd>{d.rewarded ?? 0}</dd></div>
          <div><dt className="text-caption text-muted-foreground">{t("promotionsUi.monthsEarned")}</dt><dd>{d.months_earned_this_year ?? 0} / {d.yearly_cap_months ?? 0}</dd></div>
        </dl>
      </section>
      <section className="surface-card p-6" aria-labelledby="ref-claim">
        <h2 id="ref-claim" className="section-heading mb-1">{t("promotionsUi.claimTitle")}</h2>
        {d.my_claim ? (
          <p role="status" className="text-body">{t(`promotionsUi.claimStatus.${d.my_claim.status}`)}</p>
        ) : (
          <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (code.trim()) claim.mutate(); }}>
            <label className="flex flex-col gap-1 text-body">
              {t("promotionsUi.friendCode")}
              <Input dir="ltr" value={code} maxLength={16} onChange={(e) => setCode(e.target.value)} />
            </label>
            <Button type="submit" disabled={!code.trim() || claim.isPending}>{t("promotionsUi.claim")}</Button>
          </form>
        )}
      </section>
      {note && <p role={note.ok ? "status" : "alert"} className={`text-body ${note.ok ? "" : "text-destructive"}`}>{note.text}</p>}
    </div>
  );
}

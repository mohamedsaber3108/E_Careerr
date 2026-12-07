/**
 * Spec 07 task 9: cancel at period end, and undo it, for the subscriber (or a company owner/admin).
 * The confirm states the end date and that access continues until then. Nothing is refunded.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { CalendarX2, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { useTheme } from "@/hooks/use-theme";
import { useToast } from "@/hooks/use-toast";
import {
  formatBillingDate, getCurrentSubscription, setCancelAtPeriodEnd, type SubscriptionScope,
} from "@/services/billing";

export function CancelAtPeriodEnd({ scope }: { scope: SubscriptionScope }) {
  const { t } = useTranslation();
  const { lang } = useTheme();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const key = ["current-subscription", scope];
  const q = useQuery({ queryKey: key, queryFn: () => getCurrentSubscription(scope), retry: false });
  const m = useMutation({
    mutationFn: (cancel: boolean) => setCancelAtPeriodEnd(scope, cancel),
    onSuccess: (sub) => {
      qc.setQueryData(key, sub);
      toast({ title: sub.cancel_at_period_end ? t("cancelAtPeriodEnd.doneCancel") : t("cancelAtPeriodEnd.doneUndo") });
    },
    onError: () => toast({ title: t("cancelAtPeriodEnd.failed"), variant: "destructive" }),
  });

  const sub = q.data;
  if (!sub) return null;
  const end = formatBillingDate(sub.current_period_end, lang);
  const plan = lang === "ar" ? (sub.plan_name_ar || sub.plan_name_en) : sub.plan_name_en;

  return (
    <section className="surface-card mb-6 p-6" aria-labelledby="cape-title" data-testid="cancel-at-period-end">
      <h2 id="cape-title" className="section-heading mb-2">{t("cancelAtPeriodEnd.title")}</h2>
      <p className="text-body text-muted-foreground mb-4">
        {sub.cancel_at_period_end
          ? t("cancelAtPeriodEnd.scheduled", { plan, date: end })
          : t("cancelAtPeriodEnd.renews", { plan, date: end })}
      </p>
      {sub.cancel_at_period_end ? (
        <Button variant="outline" className="gap-2" loading={m.isPending} onClick={() => m.mutate(false)}>
          <RotateCcw className="h-4 w-4" /> {t("cancelAtPeriodEnd.undo")}
        </Button>
      ) : (
        <Button variant="outline" className="gap-2" onClick={() => setConfirming(true)}>
          <CalendarX2 className="h-4 w-4" /> {t("cancelAtPeriodEnd.cancel")}
        </Button>
      )}
      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("cancelAtPeriodEnd.confirmTitle")}</AlertDialogTitle>
            <AlertDialogDescription>{t("cancelAtPeriodEnd.confirmBody", { plan, date: end })}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t("cancelAtPeriodEnd.keep")}</AlertDialogCancel>
            <AlertDialogAction onClick={() => m.mutate(true)}>{t("cancelAtPeriodEnd.confirm")}</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  );
}

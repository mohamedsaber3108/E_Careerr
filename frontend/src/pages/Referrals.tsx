import { useTranslation } from "react-i18next";
import { AppShell } from "@/components/shells/AppShell";
import { PageHeader } from "@/components/PageHeader";
import { ReferralPanel } from "@/components/pricing/ReferralPanel";

export default function Referrals() {
  const { t } = useTranslation();
  return (
    <AppShell>
      <PageHeader title={t("promotionsUi.referralsTitle")} subtitle={t("promotionsUi.referralsSubtitle")} />
      <ReferralPanel />
    </AppShell>
  );
}

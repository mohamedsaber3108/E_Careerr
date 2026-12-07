import { useState } from "react";
import { Button } from "@/components/ui/button";
import { stopAll } from "@/services/adminSources";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { ReasonDialog, useIsAr } from "./common";
import SourcesAddFromUrl, { type WizardInit } from "./SourcesAddFromUrl";
import SourcesCoverage from "./SourcesCoverage";
import SourcesAnalytics from "./SourcesAnalytics";
import SourcesHealth from "./SourcesHealth";
import SourcesIdentity from "./SourcesIdentity";
import SourcesProposals from "./SourcesProposals";
import SourcesQuality from "./SourcesQuality";
import SourcesMerge from "./SourcesMerge";
import SourcesPendingReview from "./SourcesPendingReview";
import SourcesOps from "./SourcesOps";
import SourcesRegistry from "./SourcesRegistry";

type Tab = "sources" | "queue" | "analytics" | "identity" | "proposals";

export default function SourcesModule() {
  const isAr = useIsAr();
  const [tab, setTab] = useState<Tab>("sources");
  const [stopping, setStopping] = useState(false);
  const [stopped, setStopped] = useState(false);
  const [wizard, setWizard] = useState(false);
  const [wizardInit, setWizardInit] = useState<WizardInit | undefined>(undefined);
  const tabs: { id: Tab; en: string; ar: string }[] = [
    { id: "sources", en: "Sources", ar: "المصادر" },
    { id: "queue", en: "Queue and history", ar: "الطابور والسجل" },
    { id: "analytics", en: "Analytics", ar: "التحليلات" },
    { id: "proposals", en: "Discovered employers", ar: "جهات مكتشفة" },
    { id: "identity", en: "Company identity", ar: "هوية الشركات" },
  ];

  return (
    <section aria-labelledby="src-h" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="src-h" className="text-lg font-semibold">{isAr ? "مصادر الجمع" : "Scraping sources"}</h2>
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => { setWizardInit(undefined); setWizard(true); }}>{(isAr ? ar : en).adminSourceWizard.open}</Button>
          <Button variant="destructive" onClick={() => setStopping(true)}>{isAr ? "إيقاف كل الجمع" : "Stop all scraping"}</Button>
        </div>
      </div>
      {wizard && <SourcesAddFromUrl key={wizardInit?.proposal ?? "new"} initial={wizardInit} onClose={() => setWizard(false)} />}
      {stopped && (
        <p role="status" className="rounded-md border border-destructive/40 p-3 text-sm">
          {isAr ? "تم إيقاف كل الجمع. أعد تشغيل مفتاح «scraping» من صفحة مفاتيح الميزات."
            : "All scraping is stopped. Switch `scraping` back on from Feature switches."}
        </p>
      )}
      <div role="tablist" className="flex gap-2 border-b">
        {tabs.map((t) => (
          <button
            key={t.id} role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}
            className={`px-3 py-2 text-sm ${tab === t.id ? "border-b-2 border-primary font-medium" : "text-muted-foreground"}`}
          >
            {isAr ? t.ar : t.en}
          </button>
        ))}
      </div>
      {tab === "sources" && <SourcesRegistry />}
      {tab === "queue" && <SourcesOps />}
      {tab === "analytics" && <><SourcesQuality /><SourcesCoverage /><SourcesAnalytics /><SourcesHealth /></>}
      {tab === "proposals" && (
        <SourcesProposals onAccept={(pr) => {
          setWizardInit({ url: pr.board_url || pr.careers_url || (pr.domain ? `https://${pr.domain}` : ""), name: pr.name, proposal: pr.uuid });
          setWizard(true);
        }} />
      )}
      {tab === "identity" && <><SourcesIdentity /><SourcesMerge /><SourcesPendingReview /></>}
      <ReasonDialog
        open={stopping}
        title={isAr ? "إيقاف كل الجمع" : "Stop all scraping"}
        effect={isAr
          ? "لا يبدأ أي تشغيل جديد للجمع، وتُتجاهل التشغيلات المنتظرة في الطابور عند بدئها. التشغيلات الجارية حاليًا تكتمل ولا تُنهى."
          : "No new scrape run starts, and runs already waiting in the queue do nothing when they start. Runs already in progress finish; they are not terminated."}
        confirmLabel={isAr ? "إيقاف الكل" : "Stop all"}
        onClose={() => setStopping(false)}
        onConfirm={async (reason) => {
          await stopAll(reason);
          setStopped(true);
        }}
      />
    </section>
  );
}

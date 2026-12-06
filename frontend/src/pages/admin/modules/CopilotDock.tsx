import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Bot, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { APPROVALS_PATH, CopilotPanel } from "./CopilotModule";
import { useIsAr } from "./common";

/**
 * The admin AI agent docked beside every console module (spec 05 R7.1). It knows the module the admin is on
 * and the selected record (`?record=`), links the approval request it files, and lists the scheduled duties.
 */
export default function CopilotDock({ moduleId }: { moduleId?: string }) {
  const isAr = useIsAr();
  const [open, setOpen] = useState(false);
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const record = params.get("record") ?? undefined;
  return (
    <>
      <Button
        className="fixed bottom-4 end-4 z-40 gap-2 shadow-lg" size="sm" onClick={() => setOpen((o) => !o)}
        aria-expanded={open} aria-controls="copilot-dock"
      >
        <Bot className="h-4 w-4" /> {isAr ? "المساعد الذكي" : "AI copilot"}
      </Button>
      {open && (
        <aside
          id="copilot-dock" role="complementary" aria-label={isAr ? "المساعد الذكي" : "AI copilot"}
          className="fixed bottom-16 end-4 z-40 max-h-[80vh] w-[min(28rem,calc(100vw-2rem))] overflow-y-auto rounded-xl border bg-background p-3 shadow-xl"
        >
          <div className="mb-2 flex justify-end">
            <Button size="icon" variant="ghost" aria-label={isAr ? "إغلاق" : "Close"} onClick={() => setOpen(false)}>
              <X className="h-4 w-4" />
            </Button>
          </div>
          <CopilotPanel
            context={{ module: moduleId, record }} height="40vh"
            onOpenApproval={(id) => navigate(`${APPROVALS_PATH}?id=${id}`)}
          />
        </aside>
      )}
    </>
  );
}

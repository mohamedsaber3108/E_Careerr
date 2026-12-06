import { useState } from "react";
import { Search } from "lucide-react";
import { Input } from "@/components/ui/input";
import { AdminJobsTable } from "@/components/admin/AdminJobsTable";
import { useIsAr } from "./common";
import { RecordHistoryDialog } from "./RecordHistory";
import { SavedViewsBar } from "./SavedViewsBar";

export default function JobsModule() {
  const [tableSearch, setTableSearch] = useState("");
  const [history, setHistory] = useState<{ target: string; name: string } | null>(null);
  const isAr = useIsAr();

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="absolute start-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
          <Input
            value={tableSearch}
            onChange={(e) => setTableSearch(e.target.value)}
            placeholder={isAr ? "ابحث في الوظائف..." : "Search jobs..."}
            aria-label={isAr ? "ابحث في الوظائف" : "Search jobs"}
            className="ps-10 rounded-xl"
          />
        </div>
      </div>
      <SavedViewsBar module="jobs" params={{ search: tableSearch }} onApply={(p) => setTableSearch(String(p.search ?? ""))} />
      <AdminJobsTable search={tableSearch} onHistory={(j) => setHistory({ target: `job:${j.id}`, name: j.title })} />
      <RecordHistoryDialog target={history?.target ?? null} title={history?.name ?? ""} onClose={() => setHistory(null)} />
    </div>
  );
}

import { useState } from "react";
import { Search } from "lucide-react";
import { Input } from "@/components/ui/input";
import { AdminJobsTable } from "@/components/admin/AdminJobsTable";
import { useIsAr } from "./common";

export default function JobsModule() {
  const [tableSearch, setTableSearch] = useState("");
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
            className="ps-10 rounded-xl"
          />
        </div>
      </div>
      <AdminJobsTable />
    </div>
  );
}

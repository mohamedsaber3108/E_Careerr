import { useState } from "react";
import { Search, Loader2, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useToast } from "@/hooks/use-toast";
import { apiRequest } from "@/services/client";
import { useIsAr } from "./common";

export default function VerificationTab() {
  const [searchTerm, setSearchTerm] = useState("");
  const [jobResults, setJobResults] = useState<any[]>([]);
  const [searching, setSearching] = useState(false);
  const [verification, setVerification] = useState<any>(null);
  const [verLoading, setVerLoading] = useState(false);
  const [selectedJobUuid, setSelectedJobUuid] = useState<string | null>(null);
  const [overrideScore, setOverrideScore] = useState("");
  const [overrideReason, setOverrideReason] = useState("");
  const [overriding, setOverriding] = useState(false);
  const { toast } = useToast();
  const isAr = useIsAr();

  const handleSearch = async () => {
    if (searchTerm.length < 2) return;
    setSearching(true);
    try {
      const data = await apiRequest<any>(`/admin-api/search/?q=${encodeURIComponent(searchTerm)}&limit=20`);
      setJobResults((data?.results || []).filter((r: any) => r.type === "job"));
    } catch {
      setJobResults([]);
    } finally {
      setSearching(false);
    }
  };

  const loadVerification = async (jobUuid: string) => {
    setSelectedJobUuid(jobUuid);
    setVerLoading(true);
    try {
      const data = await apiRequest<any>(`/admin-api/verification/${jobUuid}/`);
      setVerification(data);
    } catch {
      setVerification(null);
    } finally {
      setVerLoading(false);
    }
  };

  const handleOverride = async () => {
    if (!selectedJobUuid || !overrideScore || !overrideReason) return;
    setOverriding(true);
    try {
      await apiRequest<any>(`/admin-api/verification/${selectedJobUuid}/override/`, {
        method: "PATCH",
        body: { trust_score: Number(overrideScore), reason: overrideReason },
      });
      toast({ title: isAr ? "تم تطبيق التعديل بنجاح" : "Override applied successfully" });
      loadVerification(selectedJobUuid);
      setOverrideScore("");
      setOverrideReason("");
    } catch {
      toast({ title: isAr ? "فشل التعديل" : "Override failed", variant: "destructive" });
    } finally {
      setOverriding(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <ShieldCheck className="h-5 w-5 text-primary" />
        <h2 className="text-heading-3">{isAr ? "مركز التحقق" : "Verification Center"}</h2>
      </div>

      <Card><CardContent className="p-5 space-y-4">
        <h3 className="text-body font-medium">{isAr ? "البحث عن وظائف للتحقق" : "Search Jobs for Verification"}</h3>
        <div className="flex gap-2 max-w-lg">
          <Input
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder={isAr ? "ابحث في عناوين الوظائف..." : "Search job titles..."}
            onKeyDown={(e) => e.key === "Enter" && handleSearch()}
            className="rounded-xl"
          />
          <Button onClick={handleSearch} disabled={searching || searchTerm.length < 2}>
            {searching ? <Loader2 className="h-4 w-4 animate-spin" /> : isAr ? "بحث" : "Search"}
          </Button>
        </div>
        {jobResults.length > 0 && (
          <div className="space-y-2">
            {jobResults.map((job: any, i: number) => (
              <div key={job.id || i} className="flex items-center justify-between p-3 rounded-lg border hover:bg-muted/50 cursor-pointer" onClick={() => loadVerification(job.id)}>
                <div>
                  <p className="text-caption font-medium">{job.label}</p>
                  <p className="text-[10px] text-muted-foreground">{job.detail}</p>
                </div>
                <Button variant="outline" size="sm">{isAr ? "فحص التحقق" : "Check Verification"}</Button>
              </div>
            ))}
          </div>
        )}
      </CardContent></Card>

      {verLoading && (
        <div className="flex justify-center py-6"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
      )}
      {verification && !verLoading && (
        <Card><CardContent className="p-5 space-y-4">
          <h3 className="text-body font-medium">{isAr ? "تفاصيل التحقق" : "Verification Details"}</h3>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
            {verification.trust_score != null && (
              <div>
                <p className="text-[10px] text-muted-foreground">{isAr ? "درجة الثقة" : "Trust Score"}</p>
                <p className="text-heading-2 mt-1">{verification.trust_score}</p>
              </div>
            )}
            {Object.entries(verification as Record<string, unknown>).filter(([k]) => k !== "trust_score").map(([key, value]) => (
              <div key={key}>
                <p className="text-[10px] text-muted-foreground capitalize">{key.replace(/_/g, " ")}</p>
                <p className="text-caption mt-0.5">{typeof value === "object" ? JSON.stringify(value) : String(value ?? "—")}</p>
              </div>
            ))}
          </div>

          <div className="border-t pt-4 space-y-3">
            <h4 className="text-caption font-medium">{isAr ? "تعديل درجة الثقة" : "Override Trust Score"}</h4>
            <div className="flex gap-2 max-w-lg">
              <Input
                type="number"
                value={overrideScore}
                onChange={(e) => setOverrideScore(e.target.value)}
                placeholder={isAr ? "الدرجة الجديدة (0-100)" : "New score (0-100)"}
                className="rounded-xl w-40"
              />
              <Input
                value={overrideReason}
                onChange={(e) => setOverrideReason(e.target.value)}
                placeholder={isAr ? "سبب التعديل" : "Reason for override"}
                className="rounded-xl flex-1"
              />
              <Button onClick={handleOverride} disabled={overriding || !overrideScore || !overrideReason}>
                {overriding ? <Loader2 className="h-4 w-4 animate-spin" /> : isAr ? "تعديل" : "Override"}
              </Button>
            </div>
          </div>
        </CardContent></Card>
      )}
    </div>
  );
}

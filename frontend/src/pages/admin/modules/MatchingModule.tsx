import { useState } from "react";
import { Loader2, GitCompare } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { apiRequest } from "@/services/client";
import { useIsAr } from "./common";

export default function MatchingTab() {
  const [userId, setUserId] = useState("");
  const [jobUuid, setJobUuid] = useState("");
  const [result, setResult] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  const isAr = useIsAr();

  const handleDiagnose = async () => {
    if (!userId || !jobUuid) return;
    setLoading(true);
    setError(false);
    setResult(null);
    try {
      const data = await apiRequest<any>(`/admin-api/recommendations/diagnostics/?user_id=${encodeURIComponent(userId)}&job_uuid=${encodeURIComponent(jobUuid)}`);
      setResult(data);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <GitCompare className="h-5 w-5 text-primary" />
        <h2 className="text-heading-3">{isAr ? "تشخيص المطابقة" : "Match Diagnostics"}</h2>
      </div>

      <Card><CardContent className="p-5 space-y-4">
        <h3 className="text-body font-medium">{isAr ? "تشخيص مطابقة" : "Diagnose Match"}</h3>
        <p className="text-caption text-muted-foreground">{isAr ? "أدخل معرّف المستخدم ومعرّف الوظيفة (UUID) لمعرفة كيف يقيّمهما محرك المطابقة." : "Enter a user ID and job UUID to see how the matching engine scores them."}</p>
        <div className="flex flex-col sm:flex-row gap-2 max-w-2xl">
          <Input
            value={userId}
            onChange={(e) => setUserId(e.target.value)}
            placeholder={isAr ? "معرّف المستخدم" : "User ID"}
            className="rounded-xl"
          />
          <Input
            value={jobUuid}
            onChange={(e) => setJobUuid(e.target.value)}
            placeholder={isAr ? "معرّف الوظيفة (UUID)" : "Job UUID"}
            className="rounded-xl"
          />
          <Button onClick={handleDiagnose} disabled={loading || !userId || !jobUuid}>
            {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : isAr ? "تشخيص" : "Diagnose"}
          </Button>
        </div>
      </CardContent></Card>

      {error && (
        <Card><CardContent className="p-5 text-center">
          <p className="text-caption text-destructive">{isAr ? "تعذّر تحميل التشخيص. تأكد من صحة المعرّفين." : "Failed to load diagnostics. Check that both IDs are valid."}</p>
        </CardContent></Card>
      )}

      {result && (
        <div className="space-y-4">
          {result.match_breakdown ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {Object.entries(result.match_breakdown as Record<string, unknown>).map(([key, value]) => (
                <Card key={key}>
                  <CardContent className="p-5">
                    <p className="text-caption text-muted-foreground capitalize">{key.replace(/_/g, " ")}</p>
                    <p className="text-heading-2 mt-1">{typeof value === "number" ? `${Math.round(value * 100)}%` : String(value)}</p>
                  </CardContent>
                </Card>
              ))}
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {Object.entries(result as Record<string, unknown>).map(([key, value]) => (
                <Card key={key}>
                  <CardContent className="p-5">
                    <p className="text-caption text-muted-foreground capitalize">{key.replace(/_/g, " ")}</p>
                    <p className="text-heading-2 mt-1">{typeof value === "object" ? JSON.stringify(value) : String(value)}</p>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

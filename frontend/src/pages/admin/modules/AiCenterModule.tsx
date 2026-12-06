import { useState, useEffect } from "react";
import { Loader2, Brain } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { apiRequest } from "@/services/client";
import { useIsAr } from "./common";

export default function AiCenterTab() {
  const isAr = useIsAr();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  useEffect(() => {
    apiRequest<any>("/admin-api/ai-costs/")
      .then(setData)
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <div className="flex justify-center py-12"><Loader2 className="h-6 w-6 animate-spin text-muted-foreground" /></div>;

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Brain className="h-5 w-5 text-primary" />
        <h2 className="text-heading-3">{isAr ? "مركز الذكاء الاصطناعي" : "AI Center"}</h2>
      </div>
      {data ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {Object.entries(data).map(([key, value]) => (
            <Card key={key}>
              <CardContent className="p-5">
                <p className="text-caption text-muted-foreground capitalize">{key.replace(/_/g, " ")}</p>
                <p className="text-heading-2 mt-1">{typeof value === "object" ? JSON.stringify(value) : String(value)}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      ) : (
        <Card><CardContent className="p-8 text-center">
          <Brain className="h-8 w-8 text-muted-foreground mx-auto mb-2" />
          <p className="text-body text-muted-foreground">{error ? (isAr ? "تعذّر تحميل بيانات تكلفة الذكاء الاصطناعي" : "Unable to load AI cost data") : (isAr ? "لا توجد بيانات تكلفة للذكاء الاصطناعي" : "No AI cost data available")}</p>
        </CardContent></Card>
      )}
    </div>
  );
}

import { useState, useEffect } from "react";
import { Loader2 } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { StaggerContainer, StaggerItem } from "@/components/motion";
import { useToast } from "@/hooks/use-toast";
import { fetchClickAnalytics, fetchSearchAnalytics, fetchConversionAnalytics } from "@/lib/admin-api";
import { useIsAr } from "./common";

export default function AnalyticsTab() {
  const { toast } = useToast();
  const [clickData, setClickData] = useState<any>(null);
  const [searchData, setSearchData] = useState<any>(null);
  const [conversionData, setConversionData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const isAr = useIsAr();

  useEffect(() => {
    Promise.all([
      fetchClickAnalytics().catch(() => null),
      fetchSearchAnalytics().catch(() => null),
      fetchConversionAnalytics().catch(() => null),
    ]).then(([c, s, cv]) => {
      setClickData(c);
      setSearchData(s);
      setConversionData(cv);
    }).finally(() => setLoading(false));
  }, []);

  if (loading) return <div className="flex justify-center py-12"><Loader2 className="h-6 w-6 animate-spin text-muted-foreground" /></div>;

  return (
    <div className="space-y-6">
      {conversionData && (
        <StaggerContainer className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <StaggerItem><Card><CardContent className="p-5">
            <p className="text-caption text-muted-foreground">{isAr ? "إجمالي المشاهدات" : "Total Views"}</p>
            <p className="font-mono-data text-3xl font-medium text-foreground">{conversionData.total_views}</p>
          </CardContent></Card></StaggerItem>
          <StaggerItem><Card><CardContent className="p-5">
            <p className="text-caption text-muted-foreground">{isAr ? "إجمالي النقرات" : "Total Clicks"}</p>
            <p className="font-mono-data text-3xl font-medium text-foreground">{conversionData.total_clicks}</p>
          </CardContent></Card></StaggerItem>
          <StaggerItem><Card><CardContent className="p-5">
            <p className="text-caption text-muted-foreground">{isAr ? "معدل التحويل" : "Conversion Rate"}</p>
            <p className="font-mono-data text-3xl font-medium text-foreground">{conversionData.conversion_rate}</p>
          </CardContent></Card></StaggerItem>
        </StaggerContainer>
      )}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {clickData && (
          <Card><CardContent className="p-5">
            <h3 className="text-body font-medium mb-4">{isAr ? "أكثر الوظائف نقرًا" : "Top Jobs by Clicks"}</h3>
            <div className="space-y-2">
              {clickData.by_job.slice(0, 10).map((j: any) => (
                <div key={j.slug} className="flex items-center justify-between text-caption">
                  <span className="truncate max-w-[200px]">{j.title}</span>
                  <Badge variant="secondary">{j.count}</Badge>
                </div>
              ))}
              {clickData.by_job.length === 0 && <p className="text-caption text-muted-foreground">{isAr ? "لا توجد نقرات بعد" : "No clicks yet"}</p>}
            </div>
          </CardContent></Card>
        )}
        {searchData && (
          <Card><CardContent className="p-5">
            <h3 className="text-body font-medium mb-4">{isAr ? `أكثر عمليات البحث (${searchData.total_searches} إجمالًا)` : `Top Searches (${searchData.total_searches} total)`}</h3>
            <div className="space-y-2">
              {searchData.top_queries.map((s: any) => (
                <div key={s.query} className="flex items-center justify-between text-caption">
                  <span>"{s.query}"</span>
                  <Badge variant="secondary">{s.count}</Badge>
                </div>
              ))}
              {searchData.top_queries.length === 0 && <p className="text-caption text-muted-foreground">{isAr ? "لا توجد عمليات بحث بعد" : "No searches yet"}</p>}
            </div>
            {searchData.zero_result_queries.length > 0 && (
              <div className="mt-4 pt-4 border-t">
                <h4 className="text-caption font-medium mb-2 text-destructive">{isAr ? "استعلامات بلا نتائج" : "Zero-Result Queries"}</h4>
                <div className="flex flex-wrap gap-1.5">
                  {searchData.zero_result_queries.map((q: string) => (
                    <Badge key={q} variant="outline" className="text-[10px] text-destructive">{q}</Badge>
                  ))}
                </div>
              </div>
            )}
          </CardContent></Card>
        )}
        {clickData && (
          <Card><CardContent className="p-5">
            <h3 className="text-body font-medium mb-4">{isAr ? "النقرات حسب المصدر" : "Clicks by Source"}</h3>
            <div className="space-y-2">
              {clickData.by_source.map((s: any) => (
                <div key={s.name} className="flex items-center justify-between text-caption">
                  <span>{s.name}</span>
                  <Badge variant="secondary">{s.count}</Badge>
                </div>
              ))}
              {clickData.by_source.length === 0 && <p className="text-caption text-muted-foreground">{isAr ? "لا توجد بيانات" : "No data"}</p>}
            </div>
          </CardContent></Card>
        )}
      </div>
    </div>
  );
}

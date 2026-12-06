import { useState, useEffect } from "react";
import { Loader2, Star } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { apiRequest } from "@/services/client";
import { formatDistanceToNow } from "date-fns";
import { ar as arLocale } from "date-fns/locale";
import { useIsAr } from "./common";

export default function TalentTab() {
  const [pools, setPools] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const isAr = useIsAr();

  useEffect(() => {
    apiRequest<any>("/admin-api/talent-pools/")
      .then((data) => setPools(data?.results || []))
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <div className="flex justify-center py-12"><Loader2 className="h-6 w-6 animate-spin text-muted-foreground" /></div>;
  if (error) return <div className="text-center p-8 text-muted-foreground">{isAr ? "تعذّر تحميل مجمّعات المواهب." : "Failed to load talent pools."}</div>;

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Star className="h-5 w-5 text-primary" />
        <h2 className="text-heading-3">{isAr ? "مجمّعات المواهب" : "Talent Pools"}</h2>
        <Badge variant="secondary">{pools.length} {isAr ? "مجمّع" : "pools"}</Badge>
      </div>

      {pools.length > 0 ? (
        <Card>
          <div className="overflow-x-auto">
            <table className="w-full text-caption">
              <thead>
                <tr className="border-b">
                  <th className="text-start p-3 font-medium">{isAr ? "اسم المجمّع" : "Pool Name"}</th>
                  <th className="text-start p-3 font-medium">{isAr ? "الشركة" : "Company"}</th>
                  <th className="text-start p-3 font-medium">{isAr ? "المرشحون" : "Candidates"}</th>
                  <th className="text-start p-3 font-medium">{isAr ? "تاريخ الإنشاء" : "Created"}</th>
                </tr>
              </thead>
              <tbody>
                {pools.map((pool: any) => (
                  <tr key={pool.uuid} className="border-b last:border-0">
                    <td className="p-3 font-medium">{pool.name}</td>
                    <td className="p-3 text-muted-foreground">{pool.company_name || "—"}</td>
                    <td className="p-3"><Badge variant="secondary">{pool.candidate_count ?? 0}</Badge></td>
                    <td className="p-3 text-muted-foreground whitespace-nowrap">
                      {pool.created_at ? formatDistanceToNow(new Date(pool.created_at), { addSuffix: true, locale: isAr ? arLocale : undefined }) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      ) : (
        <Card><CardContent className="p-8 text-center">
          <Star className="h-8 w-8 text-muted-foreground/40 mx-auto mb-2" />
          <p className="text-body text-muted-foreground">{isAr ? "لم يتم إنشاء مجمّعات مواهب بعد" : "No talent pools created yet"}</p>
        </CardContent></Card>
      )}
    </div>
  );
}

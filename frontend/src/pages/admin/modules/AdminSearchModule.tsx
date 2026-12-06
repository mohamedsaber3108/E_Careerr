import { useState } from "react";
import { Search, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { apiRequest } from "@/services/client";
import { useIsAr, word } from "./common";

export default function AdminSearchTab() {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [searched, setSearched] = useState(false);
  const isAr = useIsAr();

  const handleSearch = async () => {
    if (query.length < 2) return;
    setLoading(true);
    setSearched(true);
    try {
      const data = await apiRequest<any>(`/admin-api/search/?q=${encodeURIComponent(query)}`);
      setResults(data?.results || []);
    } catch {
      setResults([]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Search className="h-5 w-5 text-primary" />
        <h2 className="text-heading-3">{isAr ? "البحث الشامل" : "Global Search"}</h2>
      </div>
      <div className="flex gap-2 max-w-lg">
        <Input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={isAr ? "ابحث في المستخدمين والشركات والوظائف..." : "Search users, companies, jobs..."}
          onKeyDown={(e) => e.key === "Enter" && handleSearch()}
          className="rounded-xl"
        />
        <Button onClick={handleSearch} disabled={loading || query.length < 2}>
          {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : isAr ? "بحث" : "Search"}
        </Button>
      </div>
      {searched && (
        results.length ? (
          <div className="space-y-2">
            {results.map((r, i) => (
              <Card key={i}>
                <CardContent className="p-4 flex items-center gap-4">
                  <Badge variant="outline" className="capitalize">{r.type}</Badge>
                  <div className="flex-1 min-w-0">
                    <p className="font-medium truncate">{r.label}</p>
                    <p className="text-xs text-muted-foreground truncate">{r.detail}</p>
                  </div>
                  {r.role && <Badge variant="secondary" className="text-[10px]">{word(r.role, isAr)}</Badge>}
                  {r.industry && <Badge variant="secondary" className="text-[10px]">{r.industry}</Badge>}
                  {r.status && <Badge variant="secondary" className="text-[10px]">{word(r.status, isAr)}</Badge>}
                </CardContent>
              </Card>
            ))}
          </div>
        ) : (
          <p className="text-muted-foreground">{isAr ? `لا توجد نتائج لـ «${query}»` : `No results found for "${query}"`}</p>
        )
      )}
    </div>
  );
}

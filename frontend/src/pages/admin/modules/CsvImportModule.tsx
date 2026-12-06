import { useState, useRef } from "react";
import { Loader2, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { useToast } from "@/hooks/use-toast";
import { adminCsvImport } from "@/lib/admin-api";
import { useIsAr } from "./common";

export default function CsvImportTab() {
  const { toast } = useToast();
  const isAr = useIsAr();
  const fileRef = useRef<HTMLInputElement>(null);
  const [importing, setImporting] = useState(false);
  const [result, setResult] = useState<{ imported: number; skipped: number; total: number; errors: string[] } | null>(null);

  const handleImport = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!file.name.endsWith(".csv")) {
      toast({ title: isAr ? "ملف غير صالح" : "Invalid file", description: isAr ? "يرجى رفع ملف بصيغة csv." : "Please upload a .csv file", variant: "destructive" });
      return;
    }
    setImporting(true);
    setResult(null);
    try {
      const data = await adminCsvImport(file);
      setResult(data);
      toast({ title: isAr ? `تم استيراد ${data.imported} من ${data.total} وظيفة` : `Imported ${data.imported} of ${data.total} jobs` });
    } catch (err: any) {
      toast({ title: isAr ? "فشل الاستيراد" : "Import failed", description: err.message, variant: "destructive" });
    } finally {
      setImporting(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  return (
    <div className="max-w-2xl space-y-6">
      <Card><CardContent className="p-6 space-y-4">
        <h3 className="text-body font-medium">{isAr ? "استيراد الوظائف من CSV" : "CSV Job Import"}</h3>
        <p className="text-caption text-muted-foreground">
          {isAr ? "ارفع ملف CSV بالأعمدة التالية: " : "Upload a CSV with columns: "}<code dir="ltr" className="bg-muted px-1 rounded text-[11px]">title</code> {isAr ? "(مطلوب)،" : "(required),"}{" "}
          <code dir="ltr" className="bg-muted px-1 rounded text-[11px]">company, description, location, work_mode, seniority, industry, salary_min, salary_max, currency, apply_url, source, tags</code> {isAr ? "(اختيارية)." : "(optional)."}{" "}
          {isAr ? "تُفصل الوسوم بفاصلة منقوطة. تُستورد الوظائف بحالة «قيد المراجعة»." : "Tags use semicolons. Jobs import as \"review\" status."}
        </p>
        <Button onClick={() => fileRef.current?.click()} disabled={importing} className="rounded-xl gap-1.5">
          {importing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
          {importing ? (isAr ? "جارٍ الاستيراد..." : "Importing...") : (isAr ? "اختر ملف CSV" : "Select CSV File")}
        </Button>
        <input ref={fileRef} type="file" accept=".csv" onChange={handleImport} className="hidden" />
      </CardContent></Card>
      {result && (
        <Card><CardContent className="p-5 space-y-3">
          <h4 className="text-body font-medium">{isAr ? "نتائج الاستيراد" : "Import Results"}</h4>
          <div className="grid grid-cols-3 gap-4 text-center">
            <div><p className="text-heading-2 text-primary">{result.imported}</p><p className="text-caption text-muted-foreground">{isAr ? "تم استيرادها" : "Imported"}</p></div>
            <div><p className="text-heading-2 text-destructive">{result.skipped}</p><p className="text-caption text-muted-foreground">{isAr ? "تم تخطيها" : "Skipped"}</p></div>
            <div><p className="text-heading-2">{result.total}</p><p className="text-caption text-muted-foreground">{isAr ? "الإجمالي" : "Total"}</p></div>
          </div>
          {result.errors.length > 0 && (
            <div className="p-3 bg-destructive/10 rounded-lg">
              <p className="text-caption font-medium text-destructive mb-1">{isAr ? "الأخطاء:" : "Errors:"}</p>
              {result.errors.map((e, i) => <p key={i} className="text-[11px] text-destructive">{e}</p>)}
            </div>
          )}
        </CardContent></Card>
      )}
    </div>
  );
}

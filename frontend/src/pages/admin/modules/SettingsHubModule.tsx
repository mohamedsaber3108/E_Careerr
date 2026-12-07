import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Image, ToggleLeft, Upload, type LucideIcon } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { getAdminMe } from "@/services/adminPlane";
import { StateBox, useIsAr } from "./common";

/**
 * Settings hub (spec 01 task 5): the classic dashboard's Settings tab held feature flags, the media library and the
 * CSV import. Each now has its own console module; this page links to them. A link shows only when the staff member
 * holds the permission of that module (and its switch, when it has one, is not off).
 */
const LINKS: { id: string; icon: LucideIcon; permission: string; flag?: string; en: [string, string]; ar: [string, string] }[] = [
  { id: "switches", icon: ToggleLeft, permission: "system.flags",
    en: ["Feature switches", "Turn platform features on or off, with a reason."],
    ar: ["مفاتيح الميزات", "تشغيل ميزات المنصة أو إيقافها مع ذكر السبب."] },
  { id: "media", icon: Image, permission: "content.review",
    en: ["Media library", "Upload, copy and remove files."],
    ar: ["مكتبة الوسائط", "رفع الملفات ونسخ روابطها وحذفها."] },
  { id: "csv-import", icon: Upload, permission: "jobs.import",
    en: ["CSV import", "Import jobs from a spreadsheet file."],
    ar: ["استيراد CSV", "استيراد الوظائف من ملف جدول."] },
];

export default function SettingsHubModule() {
  const isAr = useIsAr();
  const me = useQuery({ queryKey: ["admin", "me"], queryFn: getAdminMe });
  const shown = LINKS.filter((l) => me.data?.permissions.includes(l.permission) && (!l.flag || me.data.flags[l.flag] !== false));

  return (
    <section aria-labelledby="sh-h" className="space-y-4">
      <h2 id="sh-h" className="text-lg font-semibold">{isAr ? "الإعدادات" : "Settings"}</h2>
      <StateBox loading={me.isLoading} error={me.error} empty={shown.length === 0}
        emptyText={isAr ? "لا توجد إعدادات متاحة لك." : "No settings are available to you."}>
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {shown.map((l) => {
            const Icon = l.icon;
            const [title, text] = isAr ? l.ar : l.en;
            return (
              <li key={l.id}>
                <Link to={`/admin/console/${l.id}`} className="block rounded-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                  <Card className="h-full transition-colors hover:bg-muted/50">
                    <CardContent className="flex items-start gap-3 p-5">
                      <Icon className="mt-0.5 h-5 w-5 text-primary" aria-hidden="true" />
                      <div>
                        <p className="font-medium">{title}</p>
                        <p className="text-sm text-muted-foreground">{text}</p>
                      </div>
                    </CardContent>
                  </Card>
                </Link>
              </li>
            );
          })}
        </ul>
      </StateBox>
    </section>
  );
}

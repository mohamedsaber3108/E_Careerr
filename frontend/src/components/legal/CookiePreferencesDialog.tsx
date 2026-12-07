import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import type { CookieCategoryDef } from "@/services/legal";

type Prefs = Record<string, boolean>;

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  isAr: boolean;
  categories: CookieCategoryDef[];
  prefs: Prefs;
  setPrefs: (update: (p: Prefs) => Prefs) => void;
  saving: boolean;
  onReject: () => void;
  onSave: () => void;
}

const FALLBACK = [
  { key: "necessary", label: "Strictly necessary", description: "", is_essential: true, is_active: true, uuid: "necessary" },
  { key: "functional", label: "Functional", description: "", is_essential: false, is_active: true, uuid: "functional" },
  { key: "analytics", label: "Analytics", description: "", is_essential: false, is_active: true, uuid: "analytics" },
  { key: "marketing", label: "Marketing", description: "", is_essential: false, is_active: true, uuid: "marketing" },
] as CookieCategoryDef[];

/** The cookie preference manager. Loaded only when someone opens it (see CookieConsentBanner). */
export default function CookiePreferencesDialog({
  open, onOpenChange, isAr, categories, prefs, setPrefs, saving, onReject, onSave,
}: Props) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{isAr ? "تفضيلات ملفات تعريف الارتباط" : "Cookie preferences"}</DialogTitle>
          <DialogDescription>
            {isAr
              ? "ملفات تعريف الارتباط الضرورية مفعّلة دائماً ولا يمكن إيقافها. اختر الفئات الأخرى بحرية."
              : "Necessary cookies are always on and can't be turned off. Choose the rest freely."}
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4 py-2">
          {(categories.length ? categories : FALLBACK).map((cat) => (
            <div key={cat.key} className="flex items-start justify-between gap-4 rounded-xl border border-border p-3">
              <div>
                <Label className="font-medium">{cat.label}</Label>
                {cat.description && <p className="text-caption text-muted-foreground mt-0.5">{cat.description}</p>}
              </div>
              <Switch
                checked={cat.is_essential ? true : !!prefs[cat.key]}
                disabled={cat.is_essential}
                onCheckedChange={(v) => setPrefs((p) => ({ ...p, [cat.key]: v }))}
                aria-label={cat.label}
              />
            </div>
          ))}
        </div>

        <DialogFooter className="gap-2">
          <Button variant="outline" onClick={onReject} disabled={saving}>
            {isAr ? "رفض غير الضروري" : "Reject non-essential"}
          </Button>
          <Button onClick={onSave} disabled={saving}>
            {isAr ? "حفظ التفضيلات" : "Save preferences"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

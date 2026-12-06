import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bookmark, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  createSavedView, deleteSavedView, listSavedViews, type SavedViewRow, type ViewParams,
} from "@/services/adminSavedViews";
import { errorText, useIsAr } from "./common";

/**
 * P01: saved views stored on the server per staff user and module (replaces window.prompt and browser storage).
 * Hidden when the switch `admin_saved_views` is off (the list call is refused).
 */
export function SavedViewsBar({
  module, params, onApply,
}: {
  module: string;
  /** the filters in use right now; saved as they are */
  params: ViewParams;
  onApply: (params: ViewParams) => void;
}) {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const key = ["admin", "saved-views", module];
  const q = useQuery({ queryKey: key, queryFn: () => listSavedViews(module), retry: false });
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [chosen, setChosen] = useState("");

  const save = useMutation({
    mutationFn: () => createSavedView(module, name.trim(), params),
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: key });
      setOpen(false);
      setName("");
      setErr(null);
    },
    onError: (e) => setErr(errorText(e)),
  });
  const remove = useMutation({
    mutationFn: (uuid: string) => deleteSavedView(uuid),
    onSuccess: async () => { setChosen(""); await qc.invalidateQueries({ queryKey: key }); },
  });

  if (q.isError || q.isLoading) return null;
  const rows: SavedViewRow[] = q.data?.results ?? [];
  const current = rows.find((r) => r.uuid === chosen);

  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button type="button" size="sm" variant="outline" className="gap-1" onClick={() => setOpen(true)}>
        <Bookmark className="h-4 w-4" /> {isAr ? "حفظ العرض" : "Save view"}
      </Button>
      {rows.length > 0 && (
        <>
          <select aria-label={isAr ? "العروض المحفوظة" : "Saved views"} value={chosen}
            className="rounded-md border bg-background px-2 py-1.5 text-sm"
            onChange={(e) => {
              setChosen(e.target.value);
              const r = rows.find((x) => x.uuid === e.target.value);
              if (r) onApply(r.params);
            }}>
            <option value="">{isAr ? "العروض المحفوظة" : "Saved views"}</option>
            {rows.map((r) => <option key={r.uuid} value={r.uuid}>{r.name}</option>)}
          </select>
          {current && (
            <Button type="button" size="icon" variant="ghost" onClick={() => remove.mutate(current.uuid)}
              aria-label={isAr ? "حذف العرض المحفوظ" : "Delete saved view"} title={isAr ? "حذف العرض المحفوظ" : "Delete saved view"}>
              <Trash2 className="h-4 w-4" />
            </Button>
          )}
        </>
      )}
      <Dialog open={open} onOpenChange={(o) => { if (!o) { setOpen(false); setErr(null); } }}>
        <DialogContent dir={isAr ? "rtl" : "ltr"}>
          <DialogHeader>
            <DialogTitle>{isAr ? "حفظ العرض الحالي" : "Save the current view"}</DialogTitle>
            <DialogDescription>
              {isAr ? "يُحفظ هذا العرض لحسابك فقط ويظهر على أي جهاز." : "This view is saved to your account only and follows you to any device."}
            </DialogDescription>
          </DialogHeader>
          <Input aria-label={isAr ? "اسم العرض" : "View name"} value={name} maxLength={80}
            onChange={(e) => setName(e.target.value)} />
          {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>{isAr ? "إلغاء" : "Cancel"}</Button>
            <Button disabled={!name.trim() || save.isPending} onClick={() => save.mutate()}>{isAr ? "حفظ" : "Save"}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

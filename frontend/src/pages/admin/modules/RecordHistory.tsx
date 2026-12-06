import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { AdminAuditLog } from "@/components/admin/AdminAuditLog";
import { useIsAr } from "./common";

/** P01: audit history of one record (target such as company:5 or job:12) read from GET /admin-api/audit/?target=. */
export function RecordHistoryDialog({
  target, title, onClose,
}: {
  /** null keeps the dialog closed */
  target: string | null;
  title: string;
  onClose: () => void;
}) {
  const isAr = useIsAr();
  return (
    <Dialog open={target !== null} onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent dir={isAr ? "rtl" : "ltr"} className="max-w-4xl max-h-[85vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{isAr ? "السجل: " : "History: "}{title}</DialogTitle>
          <DialogDescription>
            {isAr ? "كل إجراء إداري سُجّل على هذا السجل." : "Every admin action recorded on this record."}
          </DialogDescription>
        </DialogHeader>
        {target && <AdminAuditLog target={target} />}
      </DialogContent>
    </Dialog>
  );
}

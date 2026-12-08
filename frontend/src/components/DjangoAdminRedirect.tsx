import { useEffect } from "react";
import { goToAdmin } from "@/lib/admin-url";

/** Route element for every old SPA admin path: leaves the SPA for the Django admin at /admin/. */
export default function DjangoAdminRedirect() {
  useEffect(() => {
    goToAdmin();
  }, []);
  return (
    <p role="status" className="p-8 text-center text-sm text-muted-foreground">
      Opening the admin… / جارٍ فتح لوحة الإدارة…
    </p>
  );
}

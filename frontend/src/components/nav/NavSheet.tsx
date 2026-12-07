import type { ReactNode } from "react";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";

/** The mobile menu drawer. Loaded the first time the menu button is pressed (see AuthNavbar). */
export default function NavSheet({
  open,
  onOpenChange,
  side,
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  side: "left" | "right";
  children: ReactNode;
}) {
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side={side} className="w-72 overflow-y-auto">
        <SheetTitle className="sr-only">{side === "left" ? "التنقل" : "Navigation"}</SheetTitle>  {/* left = Arabic */}
        {children}
      </SheetContent>
    </Sheet>
  );
}

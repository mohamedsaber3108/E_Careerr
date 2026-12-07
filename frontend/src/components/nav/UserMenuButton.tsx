import { CheckCircle2 } from "lucide-react";
import { Button } from "@/components/ui/button";

/** The name button shown while the account menu code loads: the same look, no menu yet. */
export function UserMenuButton({ name }: { name: string }) {
  return (
    <Button variant="ghost" size="sm" className="ms-1 rounded-lg gap-2 h-9 px-2.5" aria-haspopup="menu">
      <span className="hidden lg:flex items-center gap-1 text-caption font-medium text-foreground/70">
        {name.split(" ")[0]}
        <CheckCircle2 className="h-3 w-3 text-success" />
      </span>
    </Button>
  );
}

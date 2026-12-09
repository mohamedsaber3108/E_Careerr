import { LucideIcon } from "lucide-react";
import { ReactNode } from "react";
import { cn } from "@/lib/utils";

interface StateShellProps {
  icon: LucideIcon;
  title: string;
  description?: string;
  action?: ReactNode;
  /** "alert" interrupts screen readers (errors); "status" is polite. */
  role?: "alert" | "status";
  tone?: "default" | "destructive" | "warning";
  compact?: boolean;
  className?: string;
  testId?: string;
}

const TONES = {
  default: "border-border bg-card text-card-foreground",
  destructive: "border-destructive/30 bg-destructive/5 text-foreground",
  warning: "border-warning/30 bg-warning/5 text-foreground",
};

/** Shared layout for the state components. Logical spacing only, so it reads right in RTL. */
export function StateShell({ icon: Icon, title, description, action, role = "status", tone = "default", compact, className, testId }: StateShellProps) {
  return (
    <div
      role={role}
      data-testid={testId}
      className={cn(
        "flex flex-col items-center justify-center rounded-lg border text-center",
        compact ? "gap-1 p-3" : "gap-2 px-6 py-10",
        TONES[tone],
        className,
      )}
    >
      <Icon className={cn("text-muted-foreground", compact ? "h-5 w-5" : "h-10 w-10")} aria-hidden="true" />
      <h3 className="font-medium">{title}</h3>
      {description && <p className="max-w-md text-sm text-muted-foreground">{description}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

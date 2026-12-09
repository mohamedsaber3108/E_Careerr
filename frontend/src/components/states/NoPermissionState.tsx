import { ShieldAlert } from "lucide-react";
import { useTranslation } from "react-i18next";
import { StateShell } from "./StateShell";

export interface NoPermissionStateProps {
  message?: string;
  compact?: boolean;
  className?: string;
}

/** The API said 401 or 403: the person may not view this. No retry, because retrying cannot help. */
export function NoPermissionState({ message, compact, className }: NoPermissionStateProps) {
  const { t } = useTranslation();
  return (
    <StateShell
      testId="no-permission-state"
      role="alert"
      icon={ShieldAlert}
      title={t("states.noPermissionTitle")}
      description={message || t("states.noPermissionDesc")}
      compact={compact}
      className={className}
    />
  );
}

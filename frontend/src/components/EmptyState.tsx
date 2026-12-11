import { LucideIcon, FileX, MessageCircle, Search, ClipboardList, Bookmark, Lightbulb, Mic, Bell, AlertCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Link } from "react-router-dom";
import { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useRashidChat, RashidTool } from "@/hooks/use-rashid-chat";

interface EmptyStateProps {
  icon?: LucideIcon;
  title: string;
  description: string;
  actionLabel?: string;
  actionHref?: string;
  action?: ReactNode;
  secondaryAction?: ReactNode;
  size?: "sm" | "md" | "lg";
  variant?: "default" | "card";
  showRashid?: boolean;
  rashidTool?: RashidTool;
  rashidMessage?: string;
}

export function EmptyState({
  icon: Icon = FileX,
  title,
  description,
  actionLabel,
  actionHref,
  action,
  secondaryAction,
  size = "md",
  variant = "default",
  showRashid = true,
  rashidTool = 'career_path',
  rashidMessage,
}: EmptyStateProps) {
  const { openRashidChat } = useRashidChat();
  const { t } = useTranslation();

  const sizeClasses = {
    sm: { container: "py-8", icon: "h-12 w-12", title: "text-base", description: "text-xs" },
    md: { container: "py-20", icon: "h-16 w-16", title: "text-lg", description: "text-sm" },
    lg: { container: "py-24", icon: "h-20 w-20", title: "text-xl", description: "text-base" },
  };

  const classes = sizeClasses[size];

  const content = (
    <div className={`flex flex-col items-center justify-center text-center animate-fade-in ${classes.container}`}>
      <div className={`state-empty-icon text-muted-foreground ${classes.icon} flex items-center justify-center mb-4`} data-testid="empty-state-icon">
        <Icon className="h-full w-full" />
      </div>
      <h3 className={`font-medium mb-1 ${classes.title}`}>{title}</h3>
      <p className={`text-muted-foreground max-w-sm ${classes.description}`}>{description}</p>

      {showRashid && (
        <div className="mt-4 p-3 bg-primary/5 rounded-lg border border-primary/15 max-w-xs mx-auto">
          <div className="flex items-center gap-2 mb-2">
            <span className="text-2xl">👋</span>
            <span className="text-sm font-medium text-primary">
              {t("emptyState.rashidSays")}
            </span>
          </div>
          <p className="text-xs text-primary/80 mb-2">
            {rashidMessage ?? t("emptyState.rashidDefault")}
          </p>
          <Button
            variant="outline"
            size="sm"
            className="w-full text-xs h-8"
            onClick={() => openRashidChat(rashidTool)}
          >
            <MessageCircle className="w-3 h-3 me-1" />
            {t("emptyState.helpMe")}
          </Button>
        </div>
      )}

      {(action || actionLabel) && (
        <div className="mt-4 flex flex-col sm:flex-row gap-3 items-center">
          {action || (actionLabel && actionHref && (
            <Button asChild className="press-feedback" size="sm">
              <Link to={actionHref}>{actionLabel}</Link>
            </Button>
          ))}
          {secondaryAction}
        </div>
      )}
    </div>
  );

  if (variant === "card") {
    return <Card className="w-full">{content}</Card>;
  }

  return content;
}

// Preset empty states for common scenarios. Each preset is a component so it
// can read the active language.
export const EmptyStates = {
  NoJobs: ({ onClearFilters }: { onClearFilters?: () => void }) => {
    const { t } = useTranslation();
    return (
      <EmptyState
        icon={Search}
        title={t("emptyState.noJobsTitle")}
        description={t("emptyState.noJobsDesc")}
        action={onClearFilters && <Button onClick={onClearFilters} variant="outline" size="sm">{t("emptyState.clearFilters")}</Button>}
        showRashid={true}
        rashidTool="career_path"
        rashidMessage={t("emptyState.noJobsRashid")}
      />
    );
  },

  NoApplications: () => {
    const { t } = useTranslation();
    return (
      <EmptyState
        icon={ClipboardList}
        title={t("emptyState.noAppsTitle")}
        description={t("emptyState.noAppsDesc")}
        actionLabel={t("emptyState.findJobs")}
        actionHref="/app/jobs"
        showRashid={true}
        rashidTool="career_path"
        rashidMessage={t("emptyState.noAppsRashid")}
      />
    );
  },

  NoSavedJobs: () => {
    const { t } = useTranslation();
    return (
      <EmptyState
        icon={Bookmark}
        title={t("emptyState.noSavedTitle")}
        description={t("emptyState.noSavedDesc")}
        actionLabel={t("emptyState.browseJobs")}
        actionHref="/app/jobs"
        showRashid={true}
        rashidTool="career_path"
        rashidMessage={t("emptyState.noSavedRashid")}
      />
    );
  },

  NoRecommendations: () => {
    const { t } = useTranslation();
    return (
      <EmptyState
        icon={Lightbulb}
        title={t("emptyState.noRecTitle")}
        description={t("emptyState.noRecDesc")}
        actionLabel={t("emptyState.completeProfile")}
        actionHref="/app/career"
        showRashid={true}
        rashidTool="cv_review"
        rashidMessage={t("emptyState.noRecRashid")}
      />
    );
  },

  NoInterviews: () => {
    const { t } = useTranslation();
    return (
      <EmptyState
        icon={Mic}
        title={t("emptyState.noInterviewsTitle")}
        description={t("emptyState.noInterviewsDesc")}
        actionLabel={t("emptyState.startPractice")}
        actionHref="/app/interviews"
        showRashid={true}
        rashidTool="interview_prep"
        rashidMessage={t("emptyState.noInterviewsRashid")}
      />
    );
  },

  NoNotifications: () => {
    const { t } = useTranslation();
    return (
      <EmptyState
        icon={Bell}
        title={t("emptyState.noNotifsTitle")}
        description={t("emptyState.noNotifsDesc")}
        size="sm"
        showRashid={false}
      />
    );
  },

  NoSearchResults: ({ query }: { query?: string }) => {
    const { t } = useTranslation();
    return (
      <EmptyState
        icon={Search}
        title={query ? t("emptyState.noResultsFor", { query }) : t("emptyState.noResults")}
        description={t("emptyState.noResultsDesc")}
        size="sm"
        showRashid={true}
        rashidTool="career_path"
        rashidMessage={t("emptyState.noResultsRashid")}
      />
    );
  },

  Error: ({ message, onRetry }: { message?: string; onRetry?: () => void }) => {
    const { t } = useTranslation();
    return (
      <EmptyState
        icon={AlertCircle}
        title={t("emptyState.errorTitle")}
        description={message || t("emptyState.errorDesc")}
        action={onRetry && <Button onClick={onRetry} size="sm">{t("emptyState.tryAgain")}</Button>}
        size="sm"
        showRashid={false}
      />
    );
  },
};

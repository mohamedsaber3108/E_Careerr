import { filterLabel } from "@/lib/filter-labels";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { MapPin, Clock, Bookmark, BookmarkCheck, DollarSign, Star, AlertTriangle, Briefcase } from "lucide-react";
import { motion, useReducedMotion } from "framer-motion";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import type { Job } from "@/services/jobs";
import { formatDistanceToNow } from "date-fns";
import { MOTION } from "@/lib/motion-tokens";
import { formatNumber, isArabic } from "@/lib/format";
import { JobTrustLine } from "@/components/JobTrustLine";

interface JobCardProps {
  job: Job;
  isSaved: boolean;
  onToggleSave: (jobId: number | string) => void;
}

function isExpired(job: Job): boolean {
  if (!job.deadline) return false;
  const d = new Date(job.deadline);
  return !isNaN(d.getTime()) && d < new Date();
}

function formatPostedAgo(postedAt?: string): string {
  if (!postedAt) return "";
  const d = new Date(postedAt);
  if (isNaN(d.getTime())) return "";
  return formatDistanceToNow(d, { addSuffix: true });
}

export function JobCard({ job, isSaved, onToggleSave }: JobCardProps) {
  const { t, i18n } = useTranslation();
  const expired = isExpired(job);
  const reduced = useReducedMotion();
  const locationClass = `location-${job.location_type}`;

  // Use salary_display from API if available, otherwise format locally
  const salaryLabel = job.salary_display ||
    (job.salary_min && job.salary_max
      ? `${formatNumber(job.salary_min, i18n.language)}–${formatNumber(job.salary_max, i18n.language)} ${job.salary_currency ?? ""}`
      : job.salary_min
      ? `From ${formatNumber(job.salary_min, i18n.language)} ${job.salary_currency ?? ""}`
      : null);

  // Use posted_ago from API if available, otherwise format locally (guard invalid dates).
  const postedAgo = job.posted_ago || formatPostedAgo(job.posted_at);

  return (
    <Card className="group hover:shadow-md hover:border-primary/30 hover:-translate-y-0.5 transition-all duration-normal animate-fade-in relative overflow-hidden">
      <CardContent className="p-5">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-3 flex-1 min-w-0">
            {job.company_logo && (
              <motion.img
                layoutId={reduced ? undefined : `job-${job.id}-logo`}
                src={job.company_logo}
                alt={job.company_name}
                className="h-11 w-11 rounded-lg object-cover shrink-0 bg-muted"
                loading="eager"
                fetchPriority="high"
                transition={{ type: "spring", stiffness: 300, damping: 26 }}
              />
            )}
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2 flex-wrap">
                <Link
                  to={`/jobs/${job.slug}`}
                  className="text-body-lg font-medium text-foreground hover:text-primary transition-colors duration-fast truncate"
                >
                  <motion.span
                    layoutId={reduced ? undefined : `job-${job.id}-title`}
                    transition={{ type: "spring", stiffness: 300, damping: 26 }}
                  >
                    {job.title}
                  </motion.span>
                </Link>
                {expired && (
                  <Badge variant="destructive" className="text-[10px] px-1.5 py-0">{t("jobCardUi.expired")}</Badge>
                )}
              </div>
              <Link
                to={`/companies/${job.company_slug}`}
                className="text-body text-muted-foreground mt-0.5 hover:text-primary transition-colors block"
              >
                {job.company_name}
              </Link>
              <div className="flex items-center gap-3 mt-2 text-caption text-muted-foreground flex-wrap">
                <span className="flex items-center gap-1">
                  <MapPin className="h-3 w-3 flip-rtl" />
                  {job.location}
                </span>
                <span className={`px-2 py-0.5 rounded-full text-[10px] font-medium border ${locationClass}`}>
                  {filterLabel("locationType", job.location_type, isArabic(i18n.language))}
                </span>
                <span className="flex items-center gap-1">
                  <Clock className="h-3 w-3" />
                  {formatDistanceToNow(new Date(job.posted_at), { addSuffix: true })}
                </span>
                {salaryLabel && (
                  <span className="flex items-center gap-1 text-success">
                    <DollarSign className="h-3 w-3" />
                    {salaryLabel}
                  </span>
                )}
              </div>
              <JobTrustLine trust={job.trust} />
            </div>
          </div>
          <div className="flex flex-col items-end gap-2">
            {/* Match Score — brand-aligned */}
            {job.match_score !== null && job.match_score !== undefined && (
              <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-primary/10 border border-primary/20">
                <Star className="h-3.5 w-3.5 text-primary" />
                <span className="text-caption font-semibold text-primary">
                  {job.match_score}% <span className="font-normal">{t("jobCardUi.match")}</span>
                </span>
              </div>
            )}
            
            <Button
              variant="ghost"
              size="icon"
              className="h-8 w-8 shrink-0 text-muted-foreground hover:text-primary"
              onClick={(e) => {
                e.preventDefault();
                onToggleSave(job.id);
              }}
              aria-label={isSaved ? t("jobCardAria.unsave") : t("jobCardAria.save")}
            >
              {isSaved
                ? <BookmarkCheck className="h-4 w-4 text-primary" />
                : <Bookmark className="h-4 w-4" />}
            </Button>
          </div>
        </div>
        {job.tags && job.tags.length > 0 && (
          <div className="flex flex-wrap gap-1.5 mt-3">
            {job.tags.slice(0, 4).map((tag) => (
              <Badge key={tag.id} variant="secondary" className="text-[10px] px-2 py-0.5 rounded-full">
                {tag.name}
              </Badge>
            ))}
          </div>
        )}
        
        {/* Legitimacy Warning - Phase 1C */}
        {job.legitimacy_score !== null && job.legitimacy_score !== undefined && job.legitimacy_score < 0.5 && (
          <div className="mt-3 p-2 bg-warning/10 border border-warning/30 rounded-lg">
            <p className="text-caption text-warning-foreground flex items-center gap-1.5">
              <AlertTriangle className="h-3.5 w-3.5" />
              {t("jobCardUi.flagged")}
            </p>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

/**
 * FE-11: a row of job cards you can drag, swipe, or move with the buttons and arrow keys.
 * Built on the shared Embla carousel, so drag, keys and button direction follow RTL.
 * Use it only for a side list (for example "Similar jobs"); a main result list stays a list.
 */
import { Carousel, CarouselContent, CarouselItem, CarouselNext, CarouselPrevious } from "@/components/ui/carousel";
import { JobCard } from "@/components/JobCard";
import type { Job } from "@/services/jobs";

interface JobCarouselProps {
  jobs: Job[];
  title: string;
  isAr: boolean;
  isSaved: (id: number | string) => boolean;
  onToggleSave: (id: number | string) => void;
  testId?: string;
}

export function JobCarousel({ jobs, title, isAr, isSaved, onToggleSave, testId = "job-carousel" }: JobCarouselProps) {
  if (jobs.length === 0) return null;
  const inFlow = "static translate-x-0 translate-y-0 h-9 w-9";
  return (
    <Carousel opts={{ align: "start", containScroll: "trimSnaps" }} aria-label={title} data-testid={testId}>
      <div className="flex items-center justify-between gap-3 mb-4">
        <h2 className="text-heading-3">{title}</h2>
        {jobs.length > 1 && (
          <div className="flex items-center gap-1 shrink-0">
            <CarouselPrevious className={inFlow} label={isAr ? "الوظيفة السابقة" : "Previous job"} />
            <CarouselNext className={inFlow} label={isAr ? "الوظيفة التالية" : "Next job"} />
          </div>
        )}
      </div>
      <CarouselContent>
        {jobs.map((job, i) => (
          <CarouselItem
            key={job.id}
            className="basis-[85%] md:basis-1/2"
            aria-label={isAr ? `${i + 1} من ${jobs.length}` : `${i + 1} of ${jobs.length}`}
          >
            <JobCard job={job} isSaved={isSaved(job.id)} onToggleSave={onToggleSave} />
          </CarouselItem>
        ))}
      </CarouselContent>
    </Carousel>
  );
}

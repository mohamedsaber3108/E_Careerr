import { useEffect, useRef, useState } from "react";
import { useAuth } from "@/hooks/use-auth";
import { fetchAds, recordAdImpression, type Ad, type AdSurface } from "@/services/ads";
import { API_ORIGIN } from "@/lib/api-base";
// Named imports: the build ships only this block of each language file.
import { ads as enBlock } from "@/i18n/en.json";
import { ads as arBlock } from "@/i18n/ar.json";

function fill(text: string, values: Record<string, string>) {
  return text.replace(/\{\{(\w+)\}\}/g, (_, k) => values[k] ?? "");
}

/** Counts one view when the card is on screen (or at once where the browser has no IntersectionObserver). */
function useImpression(ref: React.RefObject<HTMLElement>, id: number, surface: AdSurface) {
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    let done = false;
    const count = () => {
      if (done) return;
      done = true;
      void recordAdImpression(id, surface).catch(() => undefined);
    };
    if (typeof IntersectionObserver === "undefined") {
      count();
      return;
    }
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) {
        count();
        observer.disconnect();
      }
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, [ref, id, surface]);
}

function AdCard({ ad, surface, isAr }: { ad: Ad; surface: AdSurface; isAr: boolean }) {
  const t = isAr ? arBlock : enBlock;
  const ref = useRef<HTMLElement>(null);
  useImpression(ref, ad.id, surface);
  return (
    <aside
      ref={ref}
      aria-label={t.region}
      data-testid="ad-card"
      className="rounded-xl border border-border/70 bg-card/60 p-4 flex flex-col gap-3 sm:flex-row sm:items-center"
    >
      {ad.image && (
        <img src={ad.image} alt={ad.image_alt} loading="lazy" className="h-20 w-full rounded-lg object-cover sm:h-16 sm:w-28" />
      )}
      <div className="min-w-0 flex-1 space-y-1">
        <p className="flex flex-wrap items-center gap-2 text-caption text-muted-foreground">
          <span className="rounded-md border border-border px-1.5 py-0.5 font-medium" data-testid="ad-label">{t.sponsored}</span>
          <span>{fill(t.by, { advertiser: ad.advertiser })}</span>
        </p>
        <p className="font-medium break-words">{ad.title}</p>
        <p className="text-caption text-muted-foreground break-words">{ad.body}</p>
      </div>
      <a
        href={`${API_ORIGIN}${ad.click_path}`}
        target="_blank"
        rel="sponsored noopener noreferrer"
        className="shrink-0 rounded-full border border-primary/40 px-4 py-2 text-body font-medium text-primary hover:bg-primary/10"
      >
        {ad.cta}
      </a>
    </aside>
  );
}

/**
 * A sponsored card (FT-17). The admin controls everything: the master switch, each place, how dense, which ad.
 * Renders nothing while loading, when the switch is off (403), on any error, and when the server sends no ad, so a
 * page never shifts or shows an error because of an ad. The "Sponsored" label is always shown.
 *
 * Only these places may use it (a test lists every file that imports this component): the dashboard, the For You
 * page, the job list and the job page. Never in a CV, an interview, coding practice, an assessment, Rashid's chat
 * or the apply flow, and never next to an Apply button: put it below the content, never between job results.
 */
export function AdSlot({ surface, isAr }: { surface: AdSurface; isAr: boolean }) {
  const lang = isAr ? "ar" : "en";
  const { isAuthenticated } = useAuth();
  const [ads, setAds] = useState<Ad[]>([]);
  useEffect(() => {
    // Signed-out visitors never get ads (the server answers 401 anyway), so the call is not even made.
    if (!isAuthenticated) {
      setAds([]);
      return;
    }
    let alive = true;
    fetchAds(surface, lang)
      .then((list) => alive && setAds(list))
      .catch(() => alive && setAds([])); // switch off (403) or any error: no ad, no message
    return () => {
      alive = false;
    };
  }, [surface, lang, isAuthenticated]);
  if (ads.length === 0) return null;
  return (
    <section className="my-6 space-y-3" data-testid="ad-slot" data-surface={surface}>
      {ads.map((ad) => (
        <AdCard key={ad.id} ad={ad} surface={surface} isAr={isAr} />
      ))}
    </section>
  );
}

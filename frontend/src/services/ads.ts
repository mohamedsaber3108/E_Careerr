import { apiRequest } from "@/services/client";

/**
 * FT-17: sponsored cards (GET /ads/serve/, apps/ads). The server answers 403 while the master switch `ads` is off,
 * and an empty list when no ad may show for this person, place or page language. Counting is by id and place only.
 */
export type AdSurface = "dashboard" | "for_you" | "jobs_list" | "job_detail";

export interface Ad {
  id: number;
  advertiser: string;
  title: string;
  body: string;
  cta: string;
  image: string;
  image_alt: string;
  /** Server path that counts the click and goes to the advertiser (never the advertiser address itself). */
  click_path: string;
  sponsored: true;
}

export async function fetchAds(surface: AdSurface, lang: "ar" | "en"): Promise<Ad[]> {
  const data = await apiRequest<{ ads: Ad[] }>("/ads/serve/", { params: { surface, lang } });
  return data?.ads ?? [];
}

export async function recordAdImpression(creative: number, surface: AdSurface): Promise<void> {
  await apiRequest("/ads/impression/", { method: "POST", body: { creative, surface } });
}

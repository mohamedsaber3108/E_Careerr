import { apiRequest, apiRequestBlob } from "./client";

/** P01: search trends (/admin-api/search-trends/, switch search_trends). Counts of normalised queries only. */
export interface TrendQuery { query: string; count: number; zero_results: number }
export interface ZeroQuery { query: string; count: number }
export interface RisingQuery { query: string; count: number; previous: number; change_pct: number | null; is_new: boolean }
export interface SearchTrends {
  days: number;
  region: string;
  language: string;
  min_count: number;
  searches: number;
  top: TrendQuery[];
  zero_results: ZeroQuery[];
  rising: RisingQuery[];
}
export interface TrendFilters { days: 7 | 30; region: string; language: string }

const A = "/admin-api/search-trends/";
const params = (f: TrendFilters) => ({
  days: f.days, ...(f.region ? { region: f.region } : {}), ...(f.language ? { language: f.language } : {}),
});

export const getSearchTrends = (f: TrendFilters) => apiRequest<SearchTrends>(A, { params: params(f) });
export const exportSearchTrends = (f: TrendFilters) => apiRequestBlob(`${A}export/`, { params: params(f) });
export const summariseSearchTrends = (f: TrendFilters, answerLanguage: "en" | "ar") =>
  apiRequest<{ ai_draft: true; text: string; model: string }>(`${A}summary/`, {
    method: "POST", body: { days: f.days, region: f.region, language: f.language, answer_language: answerLanguage },
  });

/**
 * Where the API lives. VITE_API_URL is an ORIGIN with no path ("https://api.example.com"), the same meaning
 * everywhere. Unset: the local dev server in development, and the page's own origin in a production build
 * (nginx forwards /api/ to Django), so a production bundle never calls localhost.
 */
const raw = import.meta.env.VITE_API_URL as string | undefined;

export const API_ORIGIN: string = (raw ?? (import.meta.env.DEV ? "http://localhost:8000" : "")).replace(/\/+$/, "");
export const API_V1: string = `${API_ORIGIN}/api/v1`;

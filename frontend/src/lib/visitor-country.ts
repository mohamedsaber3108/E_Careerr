/** Country code from the browser's time zone, only for the countries the job list can put first. No location request. */
const ZONES: Record<string, string> = {
  "Africa/Cairo": "EG",
  "Asia/Riyadh": "SA",
  "Asia/Dubai": "AE",
  "Asia/Qatar": "QA",
  "Asia/Kuwait": "KW",
  "Asia/Bahrain": "BH",
  "Asia/Muscat": "OM",
  "Asia/Amman": "JO",
  "Africa/Casablanca": "MA",
};

export function visitorCountry(): string | undefined {
  try {
    return ZONES[Intl.DateTimeFormat().resolvedOptions().timeZone];
  } catch {
    return undefined;
  }
}

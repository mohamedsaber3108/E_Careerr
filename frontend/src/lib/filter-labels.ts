/**
 * Jobs page active-filter chips: show the same words as the filter menus, in
 * the page language, never the raw URL value ("onsite", "internship").
 */
type Pair = { en: string; ar: string };

const LABELS: Record<string, Record<string, Pair>> = {
  locationType: {
    remote: { en: "Remote", ar: "عن بعد" },
    hybrid: { en: "Hybrid", ar: "هجين" },
    onsite: { en: "On-site", ar: "في المقر" },
    not_stated: { en: "Work mode not stated", ar: "مكان العمل غير مذكور" },
  },
  industry: {
    technology: { en: "Technology", ar: "التكنولوجيا" },
    finance: { en: "Finance", ar: "المالية" },
    healthcare: { en: "Healthcare", ar: "الرعاية الصحية" },
    education: { en: "Education", ar: "التعليم" },
    marketing: { en: "Marketing", ar: "التسويق" },
    engineering: { en: "Engineering", ar: "الهندسة" },
    design: { en: "Design", ar: "التصميم" },
    sales: { en: "Sales", ar: "المبيعات" },
    other: { en: "Other", ar: "مجال آخر" },
  },
  experienceLevel: {
    entry: { en: "Entry Level", ar: "مبتدئ" },
    mid: { en: "Mid Level", ar: "متوسط" },
    senior: { en: "Senior", ar: "خبير" },
    lead: { en: "Lead", ar: "قائد" },
    not_stated: { en: "Level not stated", ar: "المستوى غير مذكور" },
  },
  country: {
    EG: { en: "Egypt", ar: "مصر" },
    SA: { en: "Saudi Arabia", ar: "السعودية" },
    AE: { en: "United Arab Emirates", ar: "الإمارات" },
    QA: { en: "Qatar", ar: "قطر" },
    KW: { en: "Kuwait", ar: "الكويت" },
    BH: { en: "Bahrain", ar: "البحرين" },
    OM: { en: "Oman", ar: "عُمان" },
    JO: { en: "Jordan", ar: "الأردن" },
    MA: { en: "Morocco", ar: "المغرب" },
  },
  // Keys match CITY_TERMS in backend/apps/jobs/filters.py.
  city: {
    cairo: { en: "Cairo", ar: "القاهرة" },
    giza: { en: "Giza", ar: "الجيزة" },
    alexandria: { en: "Alexandria", ar: "الإسكندرية" },
    riyadh: { en: "Riyadh", ar: "الرياض" },
    jeddah: { en: "Jeddah", ar: "جدة" },
    dammam: { en: "Dammam", ar: "الدمام" },
    dubai: { en: "Dubai", ar: "دبي" },
    abu_dhabi: { en: "Abu Dhabi", ar: "أبوظبي" },
    doha: { en: "Doha", ar: "الدوحة" },
    amman: { en: "Amman", ar: "عمّان" },
    casablanca: { en: "Casablanca", ar: "الدار البيضاء" },
  },
  menaRemote: {
    "1": { en: "Remote, open to the Middle East and North Africa", ar: "عن بعد ومتاحة لمنطقة الشرق الأوسط وشمال أفريقيا" },
  },
  postedWithin: {
    "1": { en: "Last 24 hours", ar: "آخر 24 ساعة" },
    "7": { en: "Last 7 days", ar: "آخر 7 أيام" },
    "30": { en: "Last 30 days", ar: "آخر 30 يومًا" },
  },
  employmentType: {
    full_time: { en: "Full Time", ar: "دوام كامل" },
    part_time: { en: "Part Time", ar: "دوام جزئي" },
    contract: { en: "Contract", ar: "عقد" },
    internship: { en: "Internship", ar: "تدريب" },
    freelance: { en: "Freelance", ar: "عمل حر" },
  },
};

/** The chip text for one filter; an unknown value is shown as it is. */
export function filterLabel(key: string, value: string, isAr: boolean): string {
  // Own keys only: a value like "constructor" or "__proto__" must not hit Object.prototype.
  const group = Object.prototype.hasOwnProperty.call(LABELS, key) ? LABELS[key] : undefined;
  const pair = group && Object.prototype.hasOwnProperty.call(group, value) ? group[value] : undefined;
  if (!pair) return value;
  return isAr ? pair.ar : pair.en;
}

/** Label of posted_at when the source gave no date. */
export const firstSeenLabel = (isAr: boolean) => (isAr ? "أول مرة شفناها" : "First seen by us");

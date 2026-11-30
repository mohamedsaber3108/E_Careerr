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
  },
  experienceLevel: {
    entry: { en: "Entry Level", ar: "مبتدئ" },
    mid: { en: "Mid Level", ar: "متوسط" },
    senior: { en: "Senior", ar: "خبير" },
    lead: { en: "Lead", ar: "قائد" },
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
  const pair = LABELS[key]?.[value];
  if (!pair) return value;
  return isAr ? pair.ar : pair.en;
}

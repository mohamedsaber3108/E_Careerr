import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import i18next from "i18next";
import { I18nextProvider, initReactI18next } from "react-i18next";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import ResumePreview, { detectResumeLang } from "../ResumePreview";

function inst(lng: "en" | "ar") {
  const i = i18next.createInstance();
  i.use(initReactI18next).init({
    lng,
    fallbackLng: "en",
    resources: { en: { translation: en }, ar: { translation: ar } },
    interpolation: { escapeValue: false },
    react: { useSuspense: false },
  });
  return i;
}

const base = {
  personal_info: { full_name: "", email: "", phone: "", location: "" },
  summary: "",
  experience: [] as never[],
  education: [] as never[],
  skills: [] as string[],
  projects: [] as never[],
  certifications: [] as string[],
  languages: [] as string[],
};

const english = {
  ...base,
  personal_info: { ...base.personal_info, full_name: "Mona Said" },
  summary: "Backend engineer.",
  experience: [{ id: "1", company: "Acme", title: "Engineer", start_date: "2020-03-15", end_date: "", current: true, description: "" }],
};

describe("ResumePreview language", () => {
  it("an English CV opened in the Arabic UI keeps English headings, 'Present' and en-US dates", () => {
    const { container } = render(<I18nextProvider i18n={inst("ar")}><ResumePreview data={english} /></I18nextProvider>);
    expect(screen.getByText(en.resumePreview.experience)).toBeInTheDocument();
    expect(screen.queryByText(ar.resumePreview.experience)).toBeNull();
    const dates = container.textContent ?? "";
    expect(dates).toContain(en.resumePreview3.present);
    expect(dates).toContain("Mar 2020");
    expect(dates).not.toMatch(/[\u0600-\u06FF\u0660-\u0669]/);
    expect(container.querySelector(".resume-preview")).toHaveAttribute("dir", "ltr");
  });

  it("an explicit resumeLang overrides the detected language", () => {
    render(<I18nextProvider i18n={inst("en")}><ResumePreview data={english} resumeLang="ar" /></I18nextProvider>);
    expect(screen.getByText(ar.resumePreview.experience)).toBeInTheDocument();
  });

  it("detects Arabic content, and falls back to the page language for an empty CV", () => {
    const arabic = { ...english, summary: "مهندس برمجيات" };
    expect(detectResumeLang(arabic, "en")).toBe("ar");
    expect(detectResumeLang(english, "ar")).toBe("en");
    expect(detectResumeLang(base, "ar")).toBe("ar");
    expect(detectResumeLang(base, "en-US")).toBe("en");
  });
});

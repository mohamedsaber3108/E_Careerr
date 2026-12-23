/** Spec 14 E1: the trust line on job cards and pages, in English and Arabic. */
import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import i18next from "i18next";
import { I18nextProvider, initReactI18next } from "react-i18next";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { JobTrustLine, countForm } from "../JobTrustLine";
import { JobCard } from "../JobCard";
import type { Job, JobTrust } from "@/services/jobs";

function instance(lng: "en" | "ar") {
  const inst = i18next.createInstance();
  inst.use(initReactI18next).init({
    lng,
    fallbackLng: "en",
    resources: { en: { translation: en }, ar: { translation: ar } },
    interpolation: { escapeValue: false },
    react: { useSuspense: false },
  });
  return inst;
}

const base: JobTrust = { still_open: true, checked_hours_ago: 5, checked_at: "2026-12-21T07:00:00Z", repost_count: 0, ghost_warning: null };

function view(trust: JobTrust | null | undefined, lng: "en" | "ar" = "en", variant?: "card" | "page") {
  return render(
    <I18nextProvider i18n={instance(lng)}>
      <JobTrustLine trust={trust} variant={variant} />
    </I18nextProvider>,
  );
}

describe("countForm", () => {
  it("English has one and many", () => {
    expect([1, 2, 5, 11].map((n) => countForm(n, false))).toEqual(["one", "many", "many", "many"]);
  });
  it("Arabic has one, two, few (3 to 10) and many (11 and more)", () => {
    expect([1, 2, 3, 10, 11, 50].map((n) => countForm(n, true))).toEqual(["one", "two", "few", "few", "many", "many"]);
  });
});

describe("JobTrustLine", () => {
  it("renders nothing while the switch is off (trust is null or missing)", () => {
    expect(view(null).container).toBeEmptyDOMElement();
    expect(view(undefined).container).toBeEmptyDOMElement();
  });

  it("renders nothing when there is nothing true to say", () => {
    const { container } = view({ ...base, still_open: false, checked_hours_ago: null, checked_at: null });
    expect(container).toBeEmptyDOMElement();
  });

  it("says still open and how long ago it was checked", () => {
    view(base);
    expect(screen.getByTestId("job-trust-open")).toHaveTextContent("Still open · checked 5 hours ago");
    expect(screen.queryByTestId("job-trust-reposts")).toBeNull();
    expect(screen.queryByTestId("job-trust-warning")).toBeNull();
  });

  it("uses the singular and the under-an-hour forms", () => {
    view({ ...base, checked_hours_ago: 1 });
    expect(screen.getByTestId("job-trust-open")).toHaveTextContent("checked 1 hour ago");
    view({ ...base, checked_hours_ago: 0 });
    expect(screen.getAllByTestId("job-trust-open")[1]).toHaveTextContent("checked less than an hour ago");
  });

  it("shows the repost count, singular and plural", () => {
    view({ ...base, repost_count: 1 });
    expect(screen.getByTestId("job-trust-reposts")).toHaveTextContent("Posted again 1 time");
    view({ ...base, repost_count: 2 });
    expect(screen.getAllByTestId("job-trust-reposts")[1]).toHaveTextContent("Posted again 2 times");
  });

  it("shows a soft warning for many reposts, as a note", () => {
    view({ ...base, repost_count: 4, ghost_warning: "reposted_often" });
    const note = screen.getByRole("note");
    expect(note).toHaveTextContent("posted again several times");
    expect(note).toHaveTextContent("may be an old opening");
    expect(note.textContent).not.toMatch(/fake|scam|ghost/i);
  });

  it("never says still open after a failed check, and says it could not confirm", () => {
    view({ still_open: false, checked_hours_ago: null, checked_at: null, repost_count: 0, ghost_warning: "last_check_failed" });
    expect(screen.queryByTestId("job-trust-open")).toBeNull();
    expect(screen.getByRole("note")).toHaveTextContent("could not confirm this posting on the employer's page");
  });

  it("speaks Arabic with Arabic digits and the right plural form", () => {
    view({ ...base, checked_hours_ago: 5, repost_count: 4, ghost_warning: "reposted_often" }, "ar");
    expect(screen.getByTestId("job-trust-open")).toHaveTextContent("ما زالت متاحة · تم التحقق قبل ٥ ساعات");
    expect(screen.getByTestId("job-trust-reposts")).toHaveTextContent("أُعيد نشرها ٤ مرات");
    expect(screen.getByRole("note")).toHaveTextContent("أُعيد نشر هذه الوظيفة عدة مرات");
  });

  it("uses the Arabic dual and the 11-and-more forms", () => {
    view({ ...base, checked_hours_ago: 2, repost_count: 2 }, "ar");
    expect(screen.getByTestId("job-trust-open")).toHaveTextContent("تم التحقق قبل ساعتين");
    expect(screen.getByTestId("job-trust-reposts")).toHaveTextContent("أُعيد نشرها مرتين");
    view({ ...base, checked_hours_ago: 12, repost_count: 11 }, "ar");
    expect(screen.getAllByTestId("job-trust-open")[1]).toHaveTextContent("تم التحقق قبل ١٢ ساعة");
    expect(screen.getAllByTestId("job-trust-reposts")[1]).toHaveTextContent("أُعيد نشرها ١١ مرة");
  });

  it("hides the decorative icons from screen readers", () => {
    const { container } = view({ ...base, repost_count: 3, ghost_warning: "reposted_often" }, "en", "page");
    container.querySelectorAll("svg").forEach((svg) => expect(svg).toHaveAttribute("aria-hidden", "true"));
  });
});

describe("JobCard with the trust line", () => {
  const job = {
    id: 1, uuid: "u", title: "Backend Engineer", slug: "backend-engineer", company_name: "Acme", company_logo: "",
    company_slug: "acme", location: "Cairo", location_type: "onsite", industry: "technology", experience_level: "senior",
    tags: [], source_url: null, posted_at: "2026-12-20", status: "active", is_saved: false,
  } as unknown as Job;

  const card = (j: Job) =>
    render(
      <I18nextProvider i18n={instance("en")}>
        <MemoryRouter>
          <JobCard job={j} isSaved={false} onToggleSave={() => {}} />
        </MemoryRouter>
      </I18nextProvider>,
    );

  it("shows the line when the server sent trust", () => {
    card({ ...job, trust: base });
    expect(screen.getByTestId("job-trust-open")).toHaveTextContent("Still open · checked 5 hours ago");
  });

  it("shows nothing extra when trust is missing", () => {
    card(job);
    expect(screen.queryByTestId("job-trust")).toBeNull();
  });
});

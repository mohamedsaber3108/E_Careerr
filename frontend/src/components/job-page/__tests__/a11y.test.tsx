/**
 * Spec 06 task 7: automated accessibility check (axe-core) of the new job page parts, English and Arabic.
 * jsdom has no layout, so colour contrast and page-level rules are not covered here; they need the browser check
 * listed in audit/PHASE_06_REPORT.md.
 */
import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import axe from "axe-core";
import { ApplyAssistPanel } from "../ApplyAssistPanel";
import { ApplyFollowUp } from "../ApplyFollowUp";
import { CompanySnapshot } from "../CompanySnapshot";
import { JobFactsStrip } from "../JobFactsStrip";
import { JobFitView } from "../JobFitCard";
import { JobSummary } from "../JobSummary";

vi.mock("@/services/client", () => ({ apiRequest: vi.fn() }));
vi.mock("@/services/jobs", () => ({ logApplyClick: vi.fn(), answerApplyFollowup: vi.fn() }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));

async function violations(container: HTMLElement) {
  const result = await axe.run(container, {
    rules: { "color-contrast": { enabled: false }, region: { enabled: false } },
  });
  return result.violations.map((v) => `${v.id}: ${v.help}`);
}

const ext = { uuid: "u", slug: "s", can_apply_direct: true, direct_apply_url: "https://acme.example/careers/1" };

describe.each([false, true])("job page v2 accessibility (isAr=%s)", (isAr) => {
  it("has no axe violations in the new parts", async () => {
    document.documentElement.dir = isAr ? "rtl" : "ltr";
    const { container } = render(
      <MemoryRouter initialEntries={["/job?followup=5"]}>
        <JobSummary summary={{ text: "- Build APIs\n- Review code", is_ai: true }} isAr={isAr} />
        <JobFactsStrip job={{ location: "Cairo", experience_level: "mid", salary_estimate: { min: 40000, max: 60000, currency: "EGP" } }} isAr={isAr} verifiedLabel="Apply link checked" />
        <CompanySnapshot company={{ name: "Acme", slug: "acme" }} openRoles={3} snapshot={{ size: "51-200", median_response_hours: 30 }} isAr={isAr} />
        <JobFitView isAr={isAr} fit={{ overall_score: 70, breakdown: {}, strengths: [], gaps: [], recommendation: "", improvement_tips: [], matched_requirements: ["Python"], near_requirements: ["Django"], missing_requirements: ["Kafka"] }} />
        <ApplyAssistPanel job={ext} isAr={isAr} signedIn onQuickApply={() => {}} />
        <ApplyAssistPanel job={{ uuid: "q", slug: "q", on_platform_apply: true, native_quick_apply: true }} isAr={isAr} signedIn onQuickApply={() => {}} />
        <ApplyFollowUp slug="s" isAr={isAr} />
      </MemoryRouter>,
    );
    expect(await violations(container)).toEqual([]);
  });
});

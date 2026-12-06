import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { JobFactsStrip, publishedSalary } from "../JobFactsStrip";
import { JobFitView } from "../JobFitCard";
import { CompanySnapshot } from "../CompanySnapshot";
import { jobPageCopy } from "../copy";
import { JobSummary } from "../JobSummary";

vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));

describe("job page v2 (spec 06 task 1)", () => {
  it("shows a salary only when it is published", () => {
    expect(publishedSalary({})).toBeNull();
    expect(publishedSalary({ salary_display: "EGP 10,000 - 20,000" })).toBe("EGP 10,000 - 20,000");
    render(<JobFactsStrip job={{ location: "Cairo" }} isAr={false} />);
    expect(screen.getByText("Not published")).toBeInTheDocument();
  });

  it("renders matched, near and missing skills and leaves empty groups out", () => {
    render(
      <JobFitView
        isAr={false}
        fit={{
          overall_score: 70, breakdown: {}, strengths: [], gaps: [], recommendation: "Good base", improvement_tips: [],
          matched_requirements: ["Python"], missing_requirements: ["Kafka"],
        }}
      />
    );
    expect(screen.getByText("Python")).toBeInTheDocument();
    expect(screen.getByText("Kafka")).toBeInTheDocument();
    expect(screen.queryByText("Skills you are close to")).toBeNull();
    expect(screen.getByText("Good base")).toBeInTheDocument();
  });

  it("company snapshot shows open roles only when known", () => {
    const company = { name: "Acme", slug: "acme" };
    const { rerender } = render(<MemoryRouter><CompanySnapshot company={company} openRoles={null} isAr={false} /></MemoryRouter>);
    expect(screen.queryByText(/Open roles/)).toBeNull();
    rerender(<MemoryRouter><CompanySnapshot company={company} openRoles={3} isAr={false} /></MemoryRouter>);
    expect(screen.getByText(/Open roles/)).toBeInTheDocument();
  });

  it("labels a salary estimate and never shows it next to a published salary (P05)", () => {
    const estimate = { min: 40000, max: 60000, currency: "EGP" };
    const { rerender } = render(<JobFactsStrip job={{ salary_estimate: estimate }} isAr={false} />);
    expect(screen.getByText(/Estimate: 40,000–60,000 EGP/)).toBeInTheDocument();
    expect(screen.getByText(/not published by the employer/)).toBeInTheDocument();
    rerender(<JobFactsStrip job={{ salary_display: "EGP 1 - 2", salary_estimate: estimate }} isAr={false} />);
    expect(screen.queryByText(/Estimate:/)).toBeNull();
  });

  it("company snapshot shows size and reply time only when the server sent them (P05)", () => {
    const company = { name: "Acme", slug: "acme" };
    const { rerender } = render(<MemoryRouter><CompanySnapshot company={company} snapshot={null} isAr={false} /></MemoryRouter>);
    expect(screen.queryByText(/Company size/)).toBeNull();
    expect(screen.queryByText(/Usually replies in/)).toBeNull();
    rerender(<MemoryRouter><CompanySnapshot company={company} snapshot={{ size: "51-200", median_response_hours: 72 }} isAr={false} /></MemoryRouter>);
    expect(screen.getByText("51-200")).toBeInTheDocument();
    expect(screen.getByText(/3 days/)).toBeInTheDocument();
  });

  it("has the same keys in English and Arabic", () => {
    expect(Object.keys(jobPageCopy.ar).sort()).toEqual(Object.keys(jobPageCopy.en).sort());
  });

  it("shows the AI summary with an AI label, and nothing when there is none (task 2)", () => {
    const { rerender, container } = render(<JobSummary summary={{ text: "- Build APIs\n- Review code", is_ai: true }} isAr={false} />);
    expect(screen.getByText("Build APIs")).toBeInTheDocument();
    expect(screen.getByText(/AI summary of the job description/)).toBeInTheDocument();
    rerender(<JobSummary summary={null} isAr={false} />);
    expect(container).toBeEmptyDOMElement();
  });
});

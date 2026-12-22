/** Spec 14 E4: the company insight card, English and Arabic. */
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import axe from "axe-core";
import { ApiError } from "@/services/client";

const mocks = vi.hoisted(() => ({ insight: vi.fn() }));
vi.mock("@/services/jobs", () => ({ fetchCompanyInsight: mocks.insight }));

import { CompanyInsightCard } from "../CompanyInsightCard";

const DATA = {
  velocity: { window_days: 30, posted_recent: 6, posted_before: 4, trend: "up" },
  direct_apply: { open_jobs: 10, direct_jobs: 8, share: 80 },
  response: { enough_data: true, min_applications: 10, min_users: 5, applications: 20, responses: 7, rate: 35 },
};

describe("CompanyInsightCard", () => {
  beforeEach(() => {
    mocks.insight.mockReset();
  });

  it("renders nothing while the switch is off (403) and on any error", async () => {
    mocks.insight.mockRejectedValue(new ApiError("off", 403));
    const first = render(<CompanyInsightCard slug="acme" isAr={false} />);
    await new Promise((r) => setTimeout(r, 30));
    expect(first.container).toBeEmptyDOMElement();
    first.unmount();
    mocks.insight.mockRejectedValue(new Error("boom"));
    const second = render(<CompanyInsightCard slug="acme" isAr={false} />);
    await new Promise((r) => setTimeout(r, 30));
    expect(second.container).toBeEmptyDOMElement();
  });

  it("shows the three facts the server sent", async () => {
    mocks.insight.mockResolvedValue(DATA);
    render(<CompanyInsightCard slug="acme" isAr={false} />);
    expect(await screen.findByTestId("insight-velocity")).toHaveTextContent("6 jobs posted in the last 30 days");
    expect(screen.getByTestId("insight-velocity")).toHaveTextContent("Up from 4 the 30 days before");
    expect(screen.getByTestId("insight-direct")).toHaveTextContent("80% of open jobs have a verified employer apply link (8 of 10)");
    expect(screen.getByTestId("insight-response")).toHaveTextContent("35% of applications from our users reached an interview or an offer (7 of 20)");
    expect(mocks.insight).toHaveBeenCalledWith("acme");
  });

  it("says there is not enough data instead of showing a rate", async () => {
    mocks.insight.mockResolvedValue({
      ...DATA, response: { enough_data: false, min_applications: 10, min_users: 5, applications: null, responses: null, rate: null },
    });
    render(<CompanyInsightCard slug="acme" isAr={false} />);
    expect(await screen.findByTestId("insight-response")).toHaveTextContent("Not enough applications from our users yet");
    expect(screen.getByTestId("insight-response").textContent).not.toMatch(/%/);
  });

  it("handles a company with no open jobs and no postings", async () => {
    mocks.insight.mockResolvedValue({
      velocity: { window_days: 30, posted_recent: 0, posted_before: 0, trend: null },
      direct_apply: { open_jobs: 0, direct_jobs: 0, share: null },
      response: DATA.response,
    });
    render(<CompanyInsightCard slug="acme" isAr={false} />);
    expect(await screen.findByTestId("insight-velocity")).toHaveTextContent("No jobs posted in the last 60 days");
    expect(screen.getByTestId("insight-direct")).toHaveTextContent("No open jobs right now");
  });

  it("words a fall and no change", async () => {
    mocks.insight.mockResolvedValue({ ...DATA, velocity: { window_days: 30, posted_recent: 2, posted_before: 5, trend: "down" } });
    const down = render(<CompanyInsightCard slug="acme" isAr={false} />);
    expect(await screen.findByText("Down from 5 the 30 days before")).toBeInTheDocument();
    down.unmount();
    mocks.insight.mockResolvedValue({ ...DATA, velocity: { window_days: 30, posted_recent: 3, posted_before: 3, trend: "same" } });
    render(<CompanyInsightCard slug="acme" isAr={false} />);
    expect(await screen.findByText("Same as the 30 days before")).toBeInTheDocument();
  });

  it("is in Arabic", async () => {
    mocks.insight.mockResolvedValue(DATA);
    render(<CompanyInsightCard slug="acme" isAr />);
    expect(await screen.findByText("الشركة في لمحة")).toBeInTheDocument();
    expect(screen.getByTestId("insight-direct")).toHaveTextContent("من الوظائف المفتوحة لها رابط تقديم موثّق");
  });

  it("has no accessibility violations", async () => {
    mocks.insight.mockResolvedValue(DATA);
    const { container } = render(<CompanyInsightCard slug="acme" isAr={false} />);
    await screen.findByTestId("company-insight");
    expect((await axe.run(container)).violations).toEqual([]);
  });
});

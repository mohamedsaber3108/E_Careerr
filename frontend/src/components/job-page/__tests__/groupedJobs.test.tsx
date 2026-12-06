import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { GroupedJobs } from "../GroupedJobs";

const mocks = vi.hoisted(() => ({ fetchGroupedJobs: vi.fn(), signedIn: true }));
vi.mock("@/services/jobs", () => ({ fetchGroupedJobs: mocks.fetchGroupedJobs }));
vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ isAuthenticated: mocks.signedIn }) }));

const job = (id: number, title: string, extra = {}) => ({ id, slug: `j-${id}`, title, company_name: "Acme", match_score: 80, ...extra });
const wrap = (isAr = false) => render(<MemoryRouter><GroupedJobs isAr={isAr} /></MemoryRouter>);

describe("grouped listings (spec 06 task 3)", () => {
  beforeEach(() => { mocks.fetchGroupedJobs.mockReset(); mocks.signedIn = true; });

  it("shows only groups that have jobs, with the missing skill for one-skill-away", async () => {
    mocks.fetchGroupedJobs.mockResolvedValue({
      enabled: true, profile_ready: true,
      groups: { ready: [job(1, "Backend Dev")], one_skill_away: [job(2, "API Dev", { missing_skills: ["kafka"] })], next_step: [] },
    });
    wrap();
    expect(await screen.findByText("Ready to apply now")).toBeInTheDocument();
    expect(screen.getByText("One skill away")).toBeInTheDocument();
    expect(screen.queryByText("Next step in your path")).toBeNull();
    expect(screen.getByText("Missing: kafka")).toBeInTheDocument();
  });

  it("renders Arabic headings", async () => {
    mocks.fetchGroupedJobs.mockResolvedValue({ enabled: true, profile_ready: true, groups: { ready: [job(1, "X")], one_skill_away: [], next_step: [] } });
    wrap(true);
    expect(await screen.findByText("جاهز للتقديم الآن")).toBeInTheDocument();
  });

  it("renders nothing when the switch is off, and never calls the API for visitors", async () => {
    mocks.fetchGroupedJobs.mockResolvedValue({ enabled: false, profile_ready: false, groups: { ready: [], one_skill_away: [], next_step: [] } });
    const { container } = wrap();
    await waitFor(() => expect(mocks.fetchGroupedJobs).toHaveBeenCalled());
    await waitFor(() => expect(container).toBeEmptyDOMElement());
    mocks.fetchGroupedJobs.mockClear();
    mocks.signedIn = false;
    wrap();
    expect(mocks.fetchGroupedJobs).not.toHaveBeenCalled();
  });

  it("shows a loading line, then an Arabic error with retry", async () => {
    mocks.fetchGroupedJobs.mockRejectedValueOnce(new Error("down"));
    wrap(true);
    expect(screen.getByRole("status")).toHaveTextContent("نبحث عن وظائف مختارة لك");
    expect(await screen.findByRole("alert")).toHaveTextContent("تعذّر تحميل الوظائف المختارة لك.");
    mocks.fetchGroupedJobs.mockResolvedValue({ enabled: true, profile_ready: true, groups: { ready: [job(1, "X")], one_skill_away: [], next_step: [] } });
    screen.getByText("حاول مرة أخرى").click();
    expect(await screen.findByText("جاهز للتقديم الآن")).toBeInTheDocument();
  });
});

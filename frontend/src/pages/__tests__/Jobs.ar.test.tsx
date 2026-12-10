/** Jobs page in Arabic: strings come from i18n json, states render, and the layout uses logical (RTL-safe) classes. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import Jobs from "../Jobs";

const mocks = vi.hoisted(() => ({ fetchJobs: vi.fn() }));

vi.mock("@/services/jobs", () => ({ fetchJobs: mocks.fetchJobs, fetchGroupedJobs: vi.fn(), fetchSources: vi.fn().mockResolvedValue([]) }));
vi.mock("@/hooks/use-saved-jobs", () => ({ useSavedJobs: () => ({ isSaved: () => false, save: vi.fn(), remove: vi.fn() }) }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "ar", dir: "rtl" }) }));
vi.mock("@/hooks/use-seo", () => ({ usePageMeta: vi.fn() }));
vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ isAuthenticated: false, user: null }) }));
vi.mock("@/components/Layout", () => ({ Layout: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));

const renderJobs = () => render(<MemoryRouter initialEntries={["/app/jobs"]}><Jobs /></MemoryRouter>);

describe("Jobs page (Arabic)", () => {
  beforeEach(() => vi.clearAllMocks());

  it("shows the loading state with an Arabic label", () => {
    mocks.fetchJobs.mockImplementation(() => new Promise(() => {}));
    renderJobs();
    expect(screen.getByRole("status")).toHaveTextContent("جاري التحميل");
  });

  it("shows the Arabic error state and retries", async () => {
    mocks.fetchJobs.mockRejectedValue(new Error("down"));
    renderJobs();
    expect(await screen.findByText("تعذّر تحميل الوظائف")).toBeInTheDocument();
    mocks.fetchJobs.mockResolvedValue({ count: 0, results: [] });
    screen.getByText("إعادة المحاولة").click();
    expect(await screen.findByText("لا توجد وظائف تطابق عوامل التصفية")).toBeInTheDocument();
  });

  it("shows the Arabic empty state and header", async () => {
    mocks.fetchJobs.mockResolvedValue({ count: 0, results: [] });
    renderJobs();
    expect(await screen.findByText("حاول تعديل بحثك أو عوامل التصفية")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("تصفح الوظائف");
    expect(screen.getByPlaceholderText("ابحث عن وظائف...")).toBeInTheDocument();
  });

  it("shows an Arabic count and keeps pagination wrapping for 375px screens", async () => {
    mocks.fetchJobs.mockResolvedValue({ count: 20, results: [] });
    renderJobs();
    await waitFor(() => expect(screen.getByText("التالي")).toBeInTheDocument());
    expect(screen.getByText("20 وظيفة")).toBeInTheDocument();
    expect(screen.getByText("التالي").parentElement?.className).toContain("flex-wrap");
  });

  it("names every filter and sort dropdown, and lets the list column shrink on narrow screens", async () => {
    mocks.fetchJobs.mockResolvedValue({ count: 0, results: [] });
    const { container } = renderJobs();
    await screen.findByText("لا توجد وظائف تطابق عوامل التصفية");
    for (const name of ["نوع الموقع", "القطاع", "مستوى الخبرة", "ترتيب الوظائف"]) {
      expect(screen.getAllByRole("combobox", { name }).length).toBeGreaterThan(0);
    }
    expect(container.querySelector("div.flex-1.min-w-0")).not.toBeNull();
  });

  it("uses no physical left/right spacing classes", async () => {
    mocks.fetchJobs.mockResolvedValue({ count: 0, results: [] });
    const { container } = renderJobs();
    await screen.findByText("لا توجد وظائف تطابق عوامل التصفية");
    expect(container.innerHTML).not.toMatch(/class="[^"]*\b(ml|mr|pl|pr|left|right|text-left|text-right)-/);
  });
});

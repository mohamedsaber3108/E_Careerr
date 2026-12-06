/** Spec 05 R7.1: the docked admin agent sends page context, links the approval it filed, and lists scheduled duties. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";

const mocks = vi.hoisted(() => ({ apiRequest: vi.fn(), lang: "en" as "en" | "ar" }));

vi.mock("@/services/client", async (orig) => ({ ...(await orig<object>()), apiRequest: mocks.apiRequest }));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import CopilotDock from "../modules/CopilotDock";

Element.prototype.scrollIntoView = vi.fn();

const DUTIES = { duties: [
  { key: "scraping_health", title: "Scraping health", schedule: "daily", last_run: "2026-12-05T06:15:00Z", last_report: "## Scraping health\n- Sources: 3" },
  { key: "churn_risk", title: "Churn risk", schedule: "weekly", last_run: null, last_report: "" },
] };

function Where() {
  const l = useLocation();
  return <span data-testid="where">{l.pathname + l.search}</span>;
}

const wrap = (url = "/admin/console/sources?record=source:7") =>
  render(
    <MemoryRouter initialEntries={[url]}>
      <Routes>
        <Route path="/admin/console/:module" element={<><CopilotDock moduleId="sources" /><Where /></>} />
      </Routes>
    </MemoryRouter>,
  );

describe("CopilotDock", () => {
  beforeEach(() => {
    mocks.apiRequest.mockReset();
    mocks.lang = "en";
    mocks.apiRequest.mockImplementation(async (path: string, opts?: { method?: string }) => {
      if (path === "/admin-api/copilot/duties/" && !opts?.method) return DUTIES;
      if (path === "/admin-api/copilot/chat/") {
        return { response: "Filed it.", approvals: [{ id: 41, summary: "Pause source Wuzzuf", status: "pending", risk: "medium" }] };
      }
      throw new Error("unexpected " + path);
    });
  });

  it("is closed until opened, then shows the page it was opened on", async () => {
    wrap();
    expect(screen.queryByRole("complementary")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /AI copilot/ }));
    expect(await screen.findByTestId("copilot-context")).toHaveTextContent("sources · source:7");
  });

  it("sends the module and record with each question and links the approval it filed", async () => {
    wrap();
    fireEvent.click(screen.getByRole("button", { name: /AI copilot/ }));
    fireEvent.change(screen.getByPlaceholderText("Ask the copilot..."), { target: { value: "pause it" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    const link = await screen.findByTestId("copilot-approval-link");
    expect(link).toHaveTextContent("Approval request #41 is waiting for a second admin");
    expect(link).toHaveTextContent("Pause source Wuzzuf");
    const call = mocks.apiRequest.mock.calls.find((c) => c[0] === "/admin-api/copilot/chat/")!;
    expect(call[1].body).toEqual({ message: "pause it", context: { module: "sources", record: "source:7" } });
    fireEvent.click(link);
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/admin/console/approvals?id=41"));
  });

  it("lists the scheduled duties with cadence and the latest report", async () => {
    wrap();
    fireEvent.click(screen.getByRole("button", { name: /AI copilot/ }));
    const box = await screen.findByTestId("copilot-duties");
    expect(box).toHaveTextContent("Scraping health");
    expect(box).toHaveTextContent("daily");
    expect(box).toHaveTextContent("weekly");
    expect(box).toHaveTextContent("not run yet");
    fireEvent.click(screen.getAllByRole("button", { name: "Report" })[0]);
    expect(await screen.findByText(/Sources: 3/)).toBeInTheDocument();
  });

  it("renders in Arabic", async () => {
    mocks.lang = "ar";
    wrap();
    fireEvent.click(screen.getByRole("button", { name: /المساعد الذكي/ }));
    expect(await screen.findByText("المهام المجدولة")).toBeInTheDocument();
  });
});

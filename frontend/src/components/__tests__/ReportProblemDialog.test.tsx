import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { ReportProblemDialog } from "@/components/ReportProblemDialog";

const report = vi.fn();
vi.mock("@/services/adminOps", () => ({ reportProblem: (...a: unknown[]) => report(...a) }));
vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (k: string) => k }) }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ dir: "ltr", lang: "en" }) }));

describe("ReportProblemDialog", () => {
  it("sends only the path and the text, and shows thanks", async () => {
    report.mockResolvedValue({ received: true });
    render(<MemoryRouter initialEntries={["/app/jobs?x=1"]}><ReportProblemDialog open onOpenChange={() => {}} /></MemoryRouter>);
    const send = screen.getByText("reportProblem.send");
    expect(send).toBeDisabled();
    fireEvent.change(screen.getByLabelText("reportProblem.label"), { target: { value: " broken " } });
    fireEvent.click(send);
    await waitFor(() => expect(screen.getByText("reportProblem.thanks")).toBeTruthy());
    expect(report).toHaveBeenCalledWith("/app/jobs", "broken");
  });

  it("shows an error when sending fails", async () => {
    report.mockRejectedValue(new Error("x"));
    render(<MemoryRouter><ReportProblemDialog open onOpenChange={() => {}} /></MemoryRouter>);
    fireEvent.change(screen.getByLabelText("reportProblem.label"), { target: { value: "a" } });
    fireEvent.click(screen.getByText("reportProblem.send"));
    await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
  });
});

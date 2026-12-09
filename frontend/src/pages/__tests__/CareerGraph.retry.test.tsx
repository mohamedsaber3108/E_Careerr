import { describe, it, expect, vi, beforeEach } from "vitest";
import { screen, waitFor, fireEvent } from "@testing-library/react";
import { renderRtl } from "@/test/rtl";
import Page from "../CareerGraph";

const api = vi.hoisted(() => ({
  getSkillGaps: vi.fn(),
  getRoleSkillsGraph: vi.fn(),
  getCareerPathGraph: vi.fn(),
}));
vi.mock("@/services/intelligence", () => ({ intelligenceApi: api }));

describe("CareerGraph error and retry", () => {
  beforeEach(() => {
    api.getSkillGaps.mockResolvedValue({ gaps: ["SQL"] });
    api.getRoleSkillsGraph.mockResolvedValue({ skills: ["Python"] });
  });

  it("shows a message and a retry button when career paths fail, and retry refetches", async () => {
    api.getCareerPathGraph.mockRejectedValueOnce(new Error("502")).mockResolvedValueOnce({ paths: ["Staff Engineer"] });
    renderRtl(<Page />);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Engineer" } });
    fireEvent.submit(screen.getByRole("textbox").closest("form")!);
    const retry = await screen.findByRole("button", { name: "حاول مرة أخرى" });
    expect(screen.getByRole("alert").textContent).toContain("تعذّر تحميل");
    fireEvent.click(retry);
    await waitFor(() => expect(screen.getByText("Staff Engineer")).toBeTruthy());
    expect(api.getCareerPathGraph).toHaveBeenCalledTimes(2);
    expect(api.getCareerPathGraph).toHaveBeenLastCalledWith("Engineer");
  });
});

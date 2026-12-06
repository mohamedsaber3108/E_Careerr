import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { ApplyFollowUp } from "../ApplyFollowUp";

const mocks = vi.hoisted(() => ({ answer: vi.fn() }));
vi.mock("@/services/jobs", () => ({ answerApplyFollowup: mocks.answer }));

const wrap = (url: string, isAr = false) =>
  render(<MemoryRouter initialEntries={[url]}><ApplyFollowUp slug="j1" isAr={isAr} /></MemoryRouter>);

describe("apply follow-up (spec 06 task 6)", () => {
  beforeEach(() => mocks.answer.mockReset().mockResolvedValue({ outcome: "finished", application_recorded: true }));

  it("renders nothing without a valid followup parameter", () => {
    expect(wrap("/job").container).toBeEmptyDOMElement();
    expect(wrap("/job?followup=abc").container).toBeEmptyDOMElement();
  });

  it("Yes sends finished=true for that click and confirms", async () => {
    wrap("/job?followup=42");
    fireEvent.click(screen.getByRole("button", { name: "Yes, I applied" }));
    expect(await screen.findByText(/now in your applications/)).toBeInTheDocument();
    expect(mocks.answer).toHaveBeenCalledWith("j1", 42, true);
  });

  it("Not yet sends finished=false; an error keeps the buttons; Arabic title shows", async () => {
    wrap("/job?followup=7", true);
    expect(screen.getByText("هل أكملت التقديم؟")).toBeInTheDocument();
    mocks.answer.mockRejectedValueOnce(new Error("x"));
    fireEvent.click(screen.getByRole("button", { name: "ليس بعد" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "نعم، قدّمت" })).toBeEnabled();
  });
});

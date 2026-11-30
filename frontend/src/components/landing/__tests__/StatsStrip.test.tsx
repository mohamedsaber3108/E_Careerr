import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import { StatsStrip } from "@/components/landing/ScrollSections";

describe("StatsStrip (CAR-FE-06 follow-up)", () => {
  it("keeps every card and shows a dash, not a number, while a count is unknown", () => {
    render(
      <StatsStrip
        reduced
        stats={[
          { n: null, suffix: "", label: "Opportunities" },
          { n: 8, suffix: "", label: "Industries" },
        ]}
      />,
    );
    const unknownCard = screen.getByText("Opportunities").parentElement as HTMLElement;
    expect(unknownCard.textContent).toContain("—");
    expect(unknownCard.textContent).not.toMatch(/\d/);
    expect(screen.getByText("Industries")).toBeInTheDocument();
    expect(screen.getAllByText("—")).toHaveLength(1);
  });
});

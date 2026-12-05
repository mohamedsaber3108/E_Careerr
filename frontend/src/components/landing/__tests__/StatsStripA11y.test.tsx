/**
 * CAR-FE-06 follow-up (PR #48 judges): the dash has screen-reader text, and
 * the count-up never starts at 0.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { StatsStrip } from "../ScrollSections";
import { CountUp } from "@/components/motion/CountUp";

describe("StatsStrip accessibility", () => {
  it("hides the dash from screen readers and gives them words instead", () => {
    render(
      <StatsStrip
        reduced
        stats={[{ n: null, suffix: "", label: "Opportunities", unknownLabel: "not available yet" }]}
      />,
    );
    expect(screen.getByText("—").getAttribute("aria-hidden")).toBe("true");
    expect(screen.getByText("not available yet")).toBeInTheDocument();
  });

  it("uses the Arabic words on Arabic pages", () => {
    render(
      <StatsStrip
        reduced
        stats={[{ n: null, suffix: "", label: "فرصة متاحة", unknownLabel: "مش متاح لسه" }]}
      />,
    );
    expect(screen.getByText("مش متاح لسه")).toBeInTheDocument();
  });
});

describe("CountUp start value", () => {
  it("starts at the given value, not at 0, before it animates", () => {
    render(<CountUp target={100} from={70} separator={false} />);
    expect(screen.getByText("70")).toBeInTheDocument();
    expect(screen.queryByText("0")).not.toBeInTheDocument();
  });
});

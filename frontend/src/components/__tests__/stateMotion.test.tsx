/** FE-09: three state animations (empty, success, loading), CSS only, played once, off under reduced motion. */
import { describe, it, expect, vi } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

vi.mock("@/hooks/use-rashid-chat", () => ({ useRashidChat: () => ({ openRashidChat: vi.fn() }) }));

import { SuccessCheck } from "../states/SuccessCheck";
import { EmptyState } from "../EmptyState";
import { Skeleton } from "../ui/skeleton";

const css = readFileSync(join(__dirname, "..", "..", "styles", "state-motion.css"), "utf8");
const main = readFileSync(join(__dirname, "..", "..", "main.tsx"), "utf8");

function block(media: string): string {
  const start = css.indexOf(`@media (prefers-reduced-motion: ${media})`);
  expect(start).toBeGreaterThan(-1);
  return css.slice(start);
}

describe("state animations", () => {
  it("success check is decorative and carries the draw classes", () => {
    render(<SuccessCheck className="mx-auto" />);
    const svg = screen.getByTestId("success-check");
    expect(svg).toHaveAttribute("aria-hidden", "true");
    expect(svg.getAttribute("class")).toContain("state-success");
    expect(svg.getAttribute("class")).toContain("mx-auto");
    expect(svg.querySelector(".state-success-ring")).not.toBeNull();
    expect(svg.querySelector(".state-success-tick")).not.toBeNull();
  });

  it("empty state icon rises in", () => {
    render(<MemoryRouter><EmptyState title="Nothing" description="Empty" showRashid={false} /></MemoryRouter>);
    expect(screen.getByTestId("empty-state-icon")).toHaveClass("state-empty-icon");
  });

  it("loading skeleton stops pulsing under reduced motion", () => {
    const { container } = render(<Skeleton className="h-4" />);
    expect(container.firstChild).toHaveClass("animate-pulse", "motion-reduce:animate-none");
  });

  it("animations run only without reduced motion, once, with no endless loop", () => {
    const on = block("no-preference");
    expect(on.indexOf(".state-empty-icon")).toBeGreaterThan(-1);
    expect(on.indexOf(".state-success")).toBeGreaterThan(-1);
    expect(css).not.toMatch(/infinite/);
    // Animations are declared only inside the no-preference block.
    const before = css.slice(0, css.indexOf("@media"));
    expect(before).not.toMatch(/animation:/);
  });

  it("reduced motion shows everything at once and still", () => {
    const off = block("reduce");
    expect(off).toMatch(/\.state-empty-icon,\s*\.state-success\s*\{\s*animation: none/);
    expect(off).toMatch(/stroke-dashoffset: 0/);
  });

  it("starts the draw past the dash so the round cap shows no dot", () => {
    expect(block("no-preference")).toMatch(/stroke-dasharray: 100 101;\s*stroke-dashoffset: 101;/);
  });

  it("uses the kit motion tokens and is loaded by the app", () => {
    expect(css).toContain("var(--usam-motion-duration-page-fade");
    expect(css).toContain("var(--usam-motion-duration-chart-draw");
    expect(main).toContain('import "./styles/state-motion.css"');
  });
});

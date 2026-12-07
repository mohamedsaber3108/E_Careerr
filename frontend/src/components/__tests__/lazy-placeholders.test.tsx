/** Parts that load after first paint show a placeholder of the same shape, then the real control. */
import { describe, it, expect } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { lazy } from "react";
import { LazySelect } from "@/components/ui/lazy-select";
import { LazySection, SectionSkeleton } from "@/components/landing/LazySection";
import { HoverTooltip } from "@/components/ui/hover-tooltip";

describe("lazy placeholders", () => {
  it("LazySelect shows the current value in a trigger-shaped placeholder, then the real select", async () => {
    render(
      <LazySelect
        value="7"
        onValueChange={() => {}}
        ariaLabel="Posted"
        options={[{ value: "any", label: "Any time" }, { value: "7", label: "Last 7 days" }]}
      />,
    );
    const placeholder = screen.getByTestId("lazy-select-placeholder");
    expect(placeholder).toHaveTextContent("Last 7 days");
    expect(placeholder).toHaveAttribute("role", "combobox");
    await waitFor(() => expect(screen.queryByTestId("lazy-select-placeholder")).toBeNull());
    expect(screen.getByRole("combobox", { name: "Posted" })).toHaveTextContent("Last 7 days");
  });

  it("LazySection keeps the space with a skeleton while a landing section loads", async () => {
    let release: (m: { default: () => JSX.Element }) => void = () => {};
    const Slow = lazy(() => new Promise<{ default: () => JSX.Element }>((r) => { release = r; }));
    render(<LazySection minHeight={300}><Slow /></LazySection>);
    const skeleton = screen.getByTestId("section-skeleton");
    expect(skeleton).toHaveAttribute("aria-hidden", "true");
    expect((skeleton.firstChild as HTMLElement).style.minHeight).toBe("300px");
    release({ default: () => <p>section ready</p> });
    expect(await screen.findByText("section ready")).toBeInTheDocument();
  });

  it("SectionSkeleton uses theme tokens only", () => {
    const { container } = render(<SectionSkeleton />);
    expect(container.innerHTML).not.toMatch(/bg-white|bg-black|text-white|text-black/);
  });

  it("HoverTooltip renders its control at once", () => {
    render(<HoverTooltip label="Dark mode"><button type="button">theme</button></HoverTooltip>);
    expect(screen.getByRole("button", { name: "theme" })).toBeInTheDocument();
  });
});

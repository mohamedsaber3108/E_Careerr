import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ApplyNowButton } from "@/components/ApplyNowButton";

vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));

const HREF = "https://acme.example/careers/42";

describe("ApplyNowButton gate (spec 02)", () => {
  it("renders the Apply link when can_apply_direct is true", () => {
    render(<ApplyNowButton href={HREF} canApplyDirect={true} />);
    expect(screen.getByRole("link", { name: /apply now/i })).toHaveAttribute("href", HREF);
  });

  it.each([[false], [undefined]])("renders nothing when can_apply_direct is %s", (flag) => {
    render(<ApplyNowButton href={HREF} canApplyDirect={flag} />);
    expect(screen.queryByText(/apply now/i)).toBeNull();
  });

  it("still shows the disabled label when the page disables it", () => {
    render(<ApplyNowButton href="" disabled disabledLabel="Listing Expired" />);
    expect(screen.getByText("Listing Expired")).toBeInTheDocument();
  });
});

import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import { SafeJobText } from "../SafeJobText";

describe("SafeJobText", () => {
  it("keeps lists and headings and drops scripts, handlers and unknown tags", () => {
    const { container } = render(
      <SafeJobText html={'<h3 onclick="x()">Role</h3><ul><li>One</li></ul><script>bad()</script><img src=x onerror=bad()><a href="javascript:bad()">link</a>'} />,
    );
    expect(container.querySelector("h3")?.textContent).toBe("Role");
    expect(container.querySelectorAll("li")).toHaveLength(1);
    expect(container.querySelector("script, img, a, [onclick]")).toBeNull();
    expect(container.textContent).toBe("RoleOnelink");
  });

  it("shows an old job as plain text, tags and all", () => {
    const { container } = render(<SafeJobText text={"A\n<b>B</b>"} />);
    expect(container.querySelector("b")).toBeNull();
    expect(container.textContent).toContain("<b>B</b>");
  });
});

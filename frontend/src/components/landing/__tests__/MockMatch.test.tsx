/**
 * CAR-FE-06 (FE-12): the "94%" on the home page is a demo card, so it must say
 * it is an example and not the visitor's own score.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MockMatch } from "../ProductStory";

describe("MockMatch demo card", () => {
  it("labels the 94% as an illustrative example in English", () => {
    render(<MockMatch isAr={false} />);
    expect(screen.getByText("94%")).toBeInTheDocument();
    expect(screen.getByText("Illustrative example, not your score")).toBeInTheDocument();
  });

  it("labels it in Arabic on Arabic pages", () => {
    render(<MockMatch isAr />);
    expect(screen.getByText("مثال توضيحي، مش نتيجتك")).toBeInTheDocument();
  });
});

/** Spec 11 task 21: the lab page drives every state, face, flag and direction of the one controller. */
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/components/rashid/rive-probe", () => ({
  probeRiveAsset: () => Promise.resolve({ ok: false, reason: "the file answers 404" }),
}));
vi.mock("@/components/rashid/RasheedRive", () => ({ RasheedRive: () => <div data-testid="rive" /> }));
vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (k: string) => k }) }));

import RasheedLab from "../RasheedLab";

const button = (name: RegExp | string) => screen.getByRole("button", { name });
const flag = (name: string) => within(screen.getByRole("region", { name: "Layers and gaze" })).getByRole("button", { name });

describe("Rasheed lab", () => {
  it("has a button for each of the 17 states and each of the 12 faces", () => {
    render(<RasheedLab />);
    const states = within(screen.getByRole("region", { name: "States" }));
    expect(states.getAllByRole("button").length).toBe(17 + 8); // 17 states + 8 one-shot "reaction:" buttons
    expect(within(screen.getByRole("region", { name: "Faces" })).getAllByRole("button")).toHaveLength(12);
  });

  it("a state button drives the shared controller and the readout follows", () => {
    render(<RasheedLab />);
    fireEvent.click(button(/^explaining$/));
    expect(screen.getByTestId("r-state").textContent).toBe("explaining");
    expect(screen.getByTestId("r-legacy").textContent).toBe("talking");
    fireEvent.click(button(/^error$/));
    expect(screen.getByTestId("r-state").textContent).toBe("error");
  });

  it("a face button changes only the face", () => {
    render(<RasheedLab />);
    fireEvent.click(button(/^explaining$/));
    fireEvent.click(button("proud"));
    expect(screen.getByTestId("r-face").textContent).toBe("proud");
    expect(screen.getByTestId("r-state").textContent).toBe("explaining");
  });

  it("the flags combine and priority decides what shows", () => {
    render(<RasheedLab />);
    fireEvent.click(flag("thinking"));
    expect(screen.getByTestId("r-state").textContent).toBe("thinking");
    fireEvent.click(flag("talking"));
    expect(screen.getByTestId("r-state").textContent).toBe("speaking");
    expect(screen.getByTestId("r-flags").textContent).toBe("true / false / true");
  });

  it("a played reaction is dropped while speaking", () => {
    render(<RasheedLab />);
    fireEvent.click(flag("talking"));
    fireEvent.click(button("reaction: celebrating"));
    expect(screen.getByTestId("r-state").textContent).toBe("speaking");
  });

  it("the gaze readout is physical: the Arabic layout does not change it", () => {
    render(<RasheedLab />);
    fireEvent.click(button("look right"));
    expect(screen.getByTestId("r-gaze").textContent).toBe("1, 0");
    fireEvent.click(button("RTL (Arabic)"));
    expect(screen.getByTestId("r-gaze").textContent).toBe("1, 0");
    expect(screen.getByTestId("rasheed-lab").getAttribute("dir")).toBe("rtl");
    fireEvent.click(button("LTR (English)"));
    expect(screen.getByTestId("rasheed-lab").getAttribute("dir")).toBe("ltr");
  });

  it("reset returns to idle", () => {
    render(<RasheedLab />);
    fireEvent.click(flag("talking"));
    fireEvent.click(button("Reset"));
    expect(screen.getByTestId("r-state").textContent).toBe("idle");
    expect(screen.getByTestId("r-flags").textContent).toBe("false / false / false");
  });

  it("says why the Rive file is not used, and never shows Rive without a valid file", async () => {
    render(<RasheedLab />);
    expect(await screen.findByText("not used: the file answers 404")).toBeTruthy();
    fireEvent.click(button("Rive off"));
    expect(screen.queryByTestId("rive")).toBeNull();
  });
});

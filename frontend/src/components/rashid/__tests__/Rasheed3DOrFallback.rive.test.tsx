/** Spec 11 task 8: Rive is opt-in. Off, nothing changes. On, any problem with the file shows the vector character. */
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({ probe: vi.fn() }));
vi.mock("../rive-probe", () => ({ probeRiveAsset: () => h.probe() }));
vi.mock("../RasheedScene", () => ({ RasheedScene: () => <div data-testid="vector" /> }));
vi.mock("../RasheedRive", () => ({
  RasheedRive: ({ onInvalid }: { onInvalid?: (p: string[]) => void }) => (
    <button data-testid="rive" onClick={() => onInvalid?.(["bad file"])}>rive</button>
  ),
}));
vi.mock("../RasheedAvatar3D", () => ({ RasheedAvatar3D: () => <div data-testid="three-d" /> }));

async function load(renderer?: string) {
  vi.resetModules();
  if (renderer) vi.stubEnv("VITE_RASHEED_RENDERER", renderer);
  else vi.unstubAllEnvs();
  return (await import("../Rasheed3DOrFallback")).Rasheed3DOrFallback;
}

describe("Rasheed3DOrFallback with the Rive switch", () => {
  beforeEach(() => h.probe.mockReset());
  afterEach(() => vi.unstubAllEnvs());

  it("switch off (the default): the vector character, and the file is never probed", async () => {
    const Rasheed = await load();
    render(<Rasheed />);
    expect(screen.getByTestId("vector")).toBeTruthy();
    await new Promise((r) => setTimeout(r, 20));
    expect(h.probe).not.toHaveBeenCalled();
    expect(screen.queryByTestId("rive")).toBeNull();
  });

  it("switch on, file ready: the Rive character replaces the vector one", async () => {
    h.probe.mockResolvedValue({ ok: true, reason: "" });
    const Rasheed = await load("rive");
    render(<Rasheed />);
    expect(screen.getByTestId("vector")).toBeTruthy(); // the vector shows while the file is checked: no empty flash
    expect(await screen.findByTestId("rive")).toBeTruthy();
  });

  it("switch on, file missing or too big: the vector character stays", async () => {
    h.probe.mockResolvedValue({ ok: false, reason: "the file answers 404" });
    const Rasheed = await load("rive");
    render(<Rasheed />);
    await waitFor(() => expect(h.probe).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.getByTestId("vector")).toBeTruthy();
    expect(screen.queryByTestId("rive")).toBeNull();
  });

  it("switch on, file opens but breaks the contract: back to the vector character", async () => {
    h.probe.mockResolvedValue({ ok: true, reason: "" });
    const Rasheed = await load("rive");
    render(<Rasheed />);
    fireEvent.click(await screen.findByTestId("rive"));
    await waitFor(() => expect(screen.queryByTestId("rive")).toBeNull());
    expect(screen.getByTestId("vector")).toBeTruthy();
  });

  it("any other value of the switch is off", async () => {
    const Rasheed = await load("3d");
    render(<Rasheed />);
    await new Promise((r) => setTimeout(r, 20));
    expect(h.probe).not.toHaveBeenCalled();
  });
});

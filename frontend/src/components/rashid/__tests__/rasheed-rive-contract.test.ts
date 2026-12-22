/** Spec 11 task 8 and 21: the artist contract and the probe. No Rive runtime is loaded here. */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  REQUIRED_INPUTS,
  RIVE_ARTBOARD,
  RIVE_MAX_BYTES,
  RIVE_STATE_MACHINE,
  TRIGGER_FOR_STATE,
  checkRiveContract,
  emotionIndex,
  clampGaze,
  stateIndex,
  strongestViseme,
  type RiveFileInfo,
} from "../rasheed-rive-contract";
import { ONE_SHOT_SEMANTIC, SEMANTIC_STATES } from "../rasheed-machine";
import { RASHEED_EXPRESSIONS } from "../rasheed-state";
import { probeRiveAsset, resetRiveProbe } from "../rive-probe";

const good = (): RiveFileInfo => ({
  artboards: [RIVE_ARTBOARD],
  stateMachines: [RIVE_STATE_MACHINE],
  inputs: Object.entries(REQUIRED_INPUTS).map(([name, kind]) => ({ name, kind })),
  bytes: 250 * 1024,
});

describe("checkRiveContract", () => {
  it("accepts a file that has everything", () => {
    expect(checkRiveContract(good())).toEqual({ ok: true, problems: [] });
  });

  it("lists a missing artboard and a missing state machine", () => {
    const r = checkRiveContract({ ...good(), artboards: ["Other"], stateMachines: ["Other"] });
    expect(r.ok).toBe(false);
    expect(r.problems).toEqual(['missing artboard "Rasheed"', 'missing state machine "Rasheed"']);
  });

  it("lists every missing input, not only the first", () => {
    const info = good();
    info.inputs = info.inputs.filter((i) => i.name !== "talking" && i.name !== "celebrate");
    const r = checkRiveContract(info);
    expect(r.problems).toEqual(['missing boolean input "talking"', 'missing trigger input "celebrate"']);
  });

  it("refuses an input of the wrong kind", () => {
    const info = good();
    info.inputs = info.inputs.map((i) => (i.name === "emotion" ? { ...i, kind: "boolean" as const } : i));
    expect(checkRiveContract(info).problems).toEqual(['input "emotion" is boolean, must be number']);
  });

  it("refuses a file over the size limit and accepts one at the limit", () => {
    expect(checkRiveContract({ ...good(), bytes: RIVE_MAX_BYTES + 1 }).ok).toBe(false);
    expect(checkRiveContract({ ...good(), bytes: RIVE_MAX_BYTES }).ok).toBe(true);
  });

  it("an empty file fails with a long list", () => {
    const r = checkRiveContract({ artboards: [], stateMachines: [], inputs: [] });
    expect(r.ok).toBe(false);
    expect(r.problems.length).toBe(2 + Object.keys(REQUIRED_INPUTS).length);
  });
});

describe("the contract and its document agree", () => {
  const doc = readFileSync(join(__dirname, "..", "..", "..", "..", "..", "docs", "rashid", "STATE_MACHINE_ARCHITECTURE.md"), "utf8");

  it("every required input is named in the document, with the same kind", () => {
    for (const [name, kind] of Object.entries(REQUIRED_INPUTS)) {
      expect(doc, name).toContain(`\`${name}\``);
      if (kind !== "trigger") {
        const row = doc.split("\n").find((l) => l.startsWith("| `") && l.includes(`\`${name}\``));
        expect(row, name).toBeTruthy();
        expect(row!.toLowerCase(), name).toContain(kind);
      }
    }
  });

  it("the document's triggers are exactly the contract's triggers", () => {
    const line = doc.split("\n").find((l) => l.startsWith("Triggers:"))!;
    const named = [...line.matchAll(/`(\w+)`/g)].map((m) => m[1]).sort();
    const required = Object.entries(REQUIRED_INPUTS).filter(([, k]) => k === "trigger").map(([n]) => n).sort();
    expect(named).toEqual(required);
  });
});

describe("what is sent to the state machine", () => {
  it("state and emotion are the index in the documented lists", () => {
    SEMANTIC_STATES.forEach((s, i) => expect(stateIndex(s)).toBe(i));
    RASHEED_EXPRESSIONS.forEach((e, i) => expect(emotionIndex(e)).toBe(i));
    expect(emotionIndex("nonsense" as never)).toBe(0);
  });

  it("the strongest viseme wins; silence and noise are index 0", () => {
    const w = new Float32Array(15);
    expect(strongestViseme(null)).toBe(0);
    expect(strongestViseme(w)).toBe(0);
    w[3] = 0.02;
    expect(strongestViseme(w)).toBe(0);
    w[10] = 0.8;
    w[3] = 0.4;
    expect(strongestViseme(w)).toBe(10);
  });

  it("the gaze is physical: it is clamped and never mirrored, so Rasheed looks at the real element in Arabic too", () => {
    expect(clampGaze(0.5)).toBe(0.5);
    expect(clampGaze(-0.5)).toBe(-0.5);
    expect(clampGaze(3)).toBe(1);
    expect(clampGaze(-3)).toBe(-1);
    expect(clampGaze(0)).toBe(0);
    expect(clampGaze(Number.NaN)).toBe(0);
  });

  it("every trigger a state fires is in the contract, and only one-shot or presenting states fire", () => {
    for (const [state, trigger] of Object.entries(TRIGGER_FOR_STATE)) {
      expect(REQUIRED_INPUTS[trigger as string], `${state} -> ${trigger}`).toBe("trigger");
      expect(ONE_SHOT_SEMANTIC.has(state as never) || state === "demonstrating", state).toBe(true);
    }
  });
});

describe("probeRiveAsset", () => {
  beforeEach(() => resetRiveProbe());
  const answer = (init: { ok?: boolean; status?: number; type?: string; length?: string }) =>
    vi.fn(async () => ({
      ok: init.ok ?? true,
      status: init.status ?? 200,
      headers: new Headers({ ...(init.type ? { "content-type": init.type } : {}), ...(init.length ? { "content-length": init.length } : {}) }),
    })) as unknown as typeof fetch;

  it("passes a small file that is not a web page", async () => {
    expect(await probeRiveAsset(answer({ type: "application/octet-stream", length: "200000" }))).toEqual({ ok: true, reason: "" });
  });

  it("refuses a missing file, the app's web page, an oversize file and an unreachable one", async () => {
    expect((await probeRiveAsset(answer({ ok: false, status: 404 }))).reason).toBe("the file answers 404");
    resetRiveProbe();
    expect((await probeRiveAsset(answer({ type: "text/html; charset=utf-8" }))).ok).toBe(false);
    resetRiveProbe();
    const big = await probeRiveAsset(answer({ length: String(RIVE_MAX_BYTES + 1) }));
    expect(big.ok).toBe(false);
    expect(big.reason).toContain("limit is 600 KB");
    resetRiveProbe();
    const down = (async () => { throw new Error("offline"); }) as unknown as typeof fetch;
    expect(await probeRiveAsset(down)).toEqual({ ok: false, reason: "the file could not be reached" });
  });

  it("asks once per page load", async () => {
    const f = answer({});
    await probeRiveAsset(f);
    await probeRiveAsset(f);
    expect(f).toHaveBeenCalledTimes(1);
  });
});

import { Suspense, lazy, useEffect, useState } from "react";
import { RasheedAvatar } from "@/components/rashid/RasheedAvatar";
import { SEMANTIC_STATES, ONE_SHOT_SEMANTIC } from "@/components/rashid/rasheed-machine";
import { RASHEED_EXPRESSIONS, RasheedProvider, useRasheed } from "@/components/rashid/rasheed-state";
import { mirrorGaze } from "@/components/rashid/rasheed-rive-contract";
import { probeRiveAsset, type RiveProbe } from "@/components/rashid/rive-probe";

const RasheedRive = lazy(() => import("@/components/rashid/RasheedRive").then((m) => ({ default: m.RasheedRive })));

const GAZES = [
  ["left", -1, 0], ["right", 1, 0], ["up", 0, 1], ["down", 0, -1], ["centre", 0, 0],
] as const;

function Btn({ label, onClick, active }: { label: string; onClick: () => void; active?: boolean }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={`rounded-md border px-2 py-1 text-sm ${active ? "bg-primary text-primary-foreground" : "bg-background"}`}
    >
      {label}
    </button>
  );
}

function Lab() {
  const r = useRasheed();
  const [rtl, setRtl] = useState(false);
  const [useRive, setUseRive] = useState(false);
  const [probe, setProbe] = useState<RiveProbe | null>(null);
  const reduced = typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

  useEffect(() => {
    let alive = true;
    probeRiveAsset().then((p) => alive && setProbe(p));
    return () => {
      alive = false;
    };
  }, []);

  return (
    <main dir={rtl ? "rtl" : "ltr"} className="container max-w-5xl space-y-6 py-8" data-testid="rasheed-lab">
      <header>
        <h1 className="text-heading-2">Rasheed lab</h1>
        <p className="text-sm text-muted-foreground">
          Development only. Every state, face, flag and direction of the one shared controller, with the vector character and,
          when a valid file exists, the Rive character. This page is not in the production build.
        </p>
      </header>

      <section aria-label="Character" className="flex flex-wrap items-center gap-6">
        <div className="h-64 w-48 shrink-0 rounded-xl border bg-card p-2">
          {useRive && probe?.ok ? (
            <Suspense fallback={<RasheedAvatar size={160} />}>
              <RasheedRive onInvalid={() => setUseRive(false)} />
            </Suspense>
          ) : (
            <RasheedAvatar expression="idle" size={160} ring={false} />
          )}
        </div>
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm" data-testid="readout">
          <dt>state</dt><dd data-testid="r-state">{r.semantic}</dd>
          <dt>old name</dt><dd data-testid="r-legacy">{r.state}</dd>
          <dt>face</dt><dd data-testid="r-face">{r.expression}</dd>
          <dt>talking / listening / thinking</dt>
          <dd data-testid="r-flags">{String(r.isTalking)} / {String(r.isListening)} / {String(r.isThinking)}</dd>
          <dt>progress</dt><dd>{r.progress}</dd>
          <dt>gaze (sent to Rive)</dt><dd data-testid="r-gaze">{mirrorGaze(r.gaze.x, rtl)}, {r.gaze.y}</dd>
          <dt>epoch</dt><dd>{r.epoch}</dd>
          <dt>Rive file</dt>
          <dd data-testid="r-rive">{probe === null ? "checking" : probe.ok ? "found" : `not used: ${probe.reason}`}</dd>
          <dt>reduced motion</dt><dd>{reduced ? "on (Rive shows one still pose)" : "off"}</dd>
        </dl>
      </section>

      <section aria-label="Direction and renderer" className="flex flex-wrap gap-2">
        <Btn label="LTR (English)" active={!rtl} onClick={() => setRtl(false)} />
        <Btn label="RTL (Arabic)" active={rtl} onClick={() => setRtl(true)} />
        <Btn label={useRive ? "Rive on" : "Rive off"} active={useRive} onClick={() => setUseRive((v) => !v)} />
        <Btn label="Reset" onClick={r.reset} />
      </section>

      <section aria-label="States">
        <h2 className="mb-2 font-semibold">States ({SEMANTIC_STATES.length})</h2>
        <div className="flex flex-wrap gap-2">
          {SEMANTIC_STATES.map((s) => (
            <Btn key={s} label={`${s}${ONE_SHOT_SEMANTIC.has(s) ? " (one-shot)" : ""}`} active={r.semantic === s} onClick={() => r.setState(s)} />
          ))}
        </div>
        <p className="mt-2 text-xs text-muted-foreground">Play by priority (dropped while speaking, listening or thinking):</p>
        <div className="mt-1 flex flex-wrap gap-2">
          {SEMANTIC_STATES.filter((s) => ONE_SHOT_SEMANTIC.has(s)).map((s) => (
            <Btn key={s} label={`reaction: ${s}`} onClick={() => r.playReaction(s)} />
          ))}
        </div>
      </section>

      <section aria-label="Faces">
        <h2 className="mb-2 font-semibold">Faces ({RASHEED_EXPRESSIONS.length})</h2>
        <div className="flex flex-wrap gap-2">
          {RASHEED_EXPRESSIONS.map((e) => (
            <Btn key={e} label={e} active={r.expression === e} onClick={() => r.setEmotion(e)} />
          ))}
        </div>
      </section>

      <section aria-label="Layers and gaze">
        <h2 className="mb-2 font-semibold">Flags, gaze and progress</h2>
        <div className="flex flex-wrap gap-2">
          <Btn label="talking" active={r.isTalking} onClick={() => r.setTalking(!r.isTalking)} />
          <Btn label="listening" active={r.isListening} onClick={() => r.setListening(!r.isListening)} />
          <Btn label="thinking" active={r.isThinking} onClick={() => r.setThinking(!r.isThinking)} />
          {GAZES.map(([name, x, y]) => (
            <Btn key={name} label={`look ${name}`} onClick={() => r.setGaze({ x, y })} />
          ))}
        </div>
        <label className="mt-3 block text-sm">
          progress {r.progress}
          <input type="range" min={0} max={100} value={r.progress} onChange={(e) => r.setProgress(Number(e.target.value))} className="ms-2 align-middle" />
        </label>
      </section>
    </main>
  );
}

/** The lab brings its own provider so it never disturbs the page's real character. */
export default function RasheedLab() {
  return (
    <RasheedProvider>
      <Lab />
    </RasheedProvider>
  );
}

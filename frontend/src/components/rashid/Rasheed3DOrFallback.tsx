import { Component, Suspense, lazy, useEffect, useState, type ReactNode } from "react";
import { RasheedScene } from "./RasheedScene";
import { RASHEED_GLB_URL } from "./glb-url";
import { probeRiveAsset } from "./rive-probe";

/**
 * Rasheed3DOrFallback — the single drop-in point for the Rasheed character.
 *
 * Behavior:
 *   1. Probe for the GLB asset at RASHEED_GLB_URL (HEAD request).
 *   2. If present  -> lazy-load + render the real 3D <RasheedAvatar3D/> (the
 *      R3F bundle is code-split so it never bloats the initial payload).
 *   3. If absent, errors, OR the GLB fails contract validation -> render the
 *      existing animated vector <RasheedScene/> (the app keeps working today,
 *      with a real character, never a broken/incomplete 3D one).
 *
 * The moment a VALID `frontend/public/models/rasheed.glb` exists, every mount of
 * this component upgrades to 3D automatically — no other frontend change needed.
 * A GLB that loads but fails validation is treated as "not ready" and the app
 * stays on the fallback (it does NOT pretend the 3D character is complete).
 */

// Code-split: the Rive runtime and its WASM load only when the Rive renderer is switched on AND the file passed the
// probe (spec 11 task 8, decision 0012). Off by default: the vector character stays the default renderer.
const RasheedRive = lazy(() => import("./RasheedRive").then((m) => ({ default: m.RasheedRive })));
const ENABLE_RIVE = import.meta.env.VITE_RASHEED_RENDERER === "rive";

// Code-split: the entire three/R3F layer loads only when the GLB is present.
const RasheedAvatar3D = lazy(() =>
  import("./RasheedAvatar3D").then((m) => ({ default: m.RasheedAvatar3D })),
);

type Probe = "checking" | "present" | "absent";

/**
 * 3D is OPT-IN. The previously-shipped rasheed.glb is a placeholder model that
 * overrode the designed vector character everywhere — so the character redesign
 * never showed. We now render the polished, art-directable vector <RasheedScene/>
 * by default and only use the 3D path when a real, approved model is in place
 * AND this flag is explicitly enabled (set VITE_RASHEED_3D=on at build time).
 * This keeps the 3D pipeline intact for the future without letting a stand-in
 * asset hijack the hero.
 */
const ENABLE_3D = import.meta.env.VITE_RASHEED_3D === "on";

// Module-level cache so we probe once per session, not per mount.
let cachedProbe: Probe = ENABLE_3D ? "checking" : "absent";
let probePromise: Promise<Probe> | null = null;

function probeAsset(): Promise<Probe> {
  if (!ENABLE_3D) return Promise.resolve("absent");
  if (cachedProbe !== "checking") return Promise.resolve(cachedProbe);
  if (probePromise) return probePromise;
  probePromise = fetch(RASHEED_GLB_URL, { method: "HEAD" })
    .then((res) => {
      const ct = res.headers.get("content-type") ?? "";
      // A present GLB responds 200 and is NOT an HTML SPA fallback.
      const ok = res.ok && !ct.includes("text/html");
      cachedProbe = ok ? "present" : "absent";
      return cachedProbe;
    })
    .catch(() => {
      cachedProbe = "absent";
      return cachedProbe;
    });
  return probePromise;
}

/** Catches load/validation errors from the 3D layer and shows the fallback. */
class Avatar3DBoundary extends Component<
  { fallback: ReactNode; children: ReactNode },
  { failed: boolean }
> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(error: unknown) {
    // eslint-disable-next-line no-console
    console.warn("[Rasheed] 3D layer failed, using vector fallback:", error);
  }
  render() {
    if (this.state.failed) return <>{this.props.fallback}</>;
    return <>{this.props.children}</>;
  }
}

interface Props {
  className?: string;
  frame?: "bust" | "full";
  /** Rendered while probing (defaults to the vector scene, so no flash of empty). */
  fallback?: ReactNode;
}

/**
 * The Rive gate. Used only when VITE_RASHEED_RENDERER=rive. The vector (or 3D) character shows while the file is
 * checked, and again whenever the file is missing, too big, fails the contract, or the runtime throws.
 */
function RiveOrFallback({ className, fallback }: { className: string; fallback: ReactNode }) {
  const [state, setState] = useState<"checking" | "ready" | "refused">("checking");

  useEffect(() => {
    let alive = true;
    probeRiveAsset().then((p) => alive && setState(p.ok ? "ready" : "refused"));
    return () => {
      alive = false;
    };
  }, []);

  if (state !== "ready") return <>{fallback}</>;
  return (
    <div className={`relative aspect-[3/4] w-full max-w-[440px] mx-auto ${className}`}>
      <Avatar3DBoundary fallback={fallback}>
        <Suspense fallback={fallback}>
          <RasheedRive onInvalid={() => setState("refused")} />
        </Suspense>
      </Avatar3DBoundary>
    </div>
  );
}

export function Rasheed3DOrFallback(props: Props) {
  const vectorOr3d = <Rasheed3DOrVector {...props} />;
  if (!ENABLE_RIVE) return vectorOr3d;
  return <RiveOrFallback className={props.className ?? ""} fallback={vectorOr3d} />;
}

function Rasheed3DOrVector({ className = "", frame = "bust", fallback }: Props) {
  const [probe, setProbe] = useState<Probe>(cachedProbe);

  useEffect(() => {
    let alive = true;
    probeAsset().then((p) => alive && setProbe(p));
    return () => {
      alive = false;
    };
  }, []);

  const vector = fallback ?? <RasheedScene className={className} />;

  if (probe === "present") {
    return (
      <div className={`relative aspect-[3/4] w-full max-w-[440px] mx-auto ${className}`}>
        <Avatar3DBoundary fallback={vector}>
          <Suspense fallback={vector}>
            <RasheedAvatar3D frame={frame} />
          </Suspense>
        </Avatar3DBoundary>
      </div>
    );
  }

  // checking or absent -> vector fallback (real working character).
  return <>{vector}</>;
}

export default Rasheed3DOrFallback;

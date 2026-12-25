/**
 * rasheed-modes: how Rasheed is shown on a page (spec 11 R16, R17; docs/rashid/PLATFORM_CONTEXT_MAP.md).
 * Pure data and functions. Every mode reads the ONE controller of the page (the provider in rasheed-state.tsx), so a
 * full-size Rasheed and a floating one never disagree about what he is doing.
 */

export const PRESENTATION_MODES = ["full", "compact", "floating", "tour", "voiceCoach", "reaction"] as const;
export type RasheedMode = (typeof PRESENTATION_MODES)[number];

export function isRasheedMode(value: unknown): value is RasheedMode {
  return typeof value === "string" && (PRESENTATION_MODES as readonly string[]).includes(value);
}

export interface ModeSpec {
  /** Camera frame for the 3D and Rive renderers. */
  frame: "bust" | "full";
  /** Width in CSS pixels. `null` means "fill the parent, up to 440". */
  width: number | null;
  /** Fixed to the corner on the inline end (right in English, left in Arabic) instead of sitting in the page flow. */
  floating: boolean;
  /** Show the caption bubble (the controller's `message`). */
  caption: boolean;
  /** Show step controls (previous, next, stop). */
  tourControls: boolean;
  /** The mode needs voice. It falls back to `compact` while voice is not available (voice is OFF today). */
  needsVoice: boolean;
  /** Shown only when the controller has something to show; renders nothing at rest. */
  onlyWhenActive: boolean;
}

export const MODE_SPECS: Readonly<Record<RasheedMode, ModeSpec>> = {
  full: { frame: "full", width: null, floating: false, caption: true, tourControls: false, needsVoice: false, onlyWhenActive: false },
  compact: { frame: "bust", width: 160, floating: false, caption: true, tourControls: false, needsVoice: false, onlyWhenActive: false },
  // Floating shows only while it has something to say. The always-present avatar is the companion (RasheedCompanion);
  // a second one at rest would be a second character in the same corner.
  floating: { frame: "bust", width: 112, floating: true, caption: true, tourControls: false, needsVoice: false, onlyWhenActive: true },
  tour: { frame: "bust", width: 144, floating: true, caption: true, tourControls: true, needsVoice: false, onlyWhenActive: true },
  voiceCoach: { frame: "bust", width: 200, floating: false, caption: true, tourControls: false, needsVoice: true, onlyWhenActive: false },
  reaction: { frame: "bust", width: 96, floating: true, caption: true, tourControls: false, needsVoice: false, onlyWhenActive: true },
};

/** The mode that really shows: a voice mode without voice becomes compact. */
export function effectiveMode(mode: RasheedMode, voiceAvailable: boolean): RasheedMode {
  return MODE_SPECS[mode].needsVoice && !voiceAvailable ? "compact" : mode;
}

/** Which mode a page asks for (docs/rashid/PLATFORM_CONTEXT_MAP.md). Unknown pages get `compact`. */
export function modeForPath(pathname: string): RasheedMode {
  const p = pathname.replace(/\/+$/, "") || "/";
  if (p === "/" || p === "/rashid") return "full";
  if (p.startsWith("/app/onboarding")) return "tour";
  if (p.startsWith("/app/interviews")) return "voiceCoach";
  return "compact";
}

// ---- employer mode (R17) ------------------------------------------------------------------------------------

export type RasheedVariant = "candidate" | "employer";

/** The employer area. The blazer and the employer messages show here and nowhere else. */
export function isEmployerPath(pathname: string): boolean {
  return /^\/(app\/)?employer(\/|$)/.test(pathname);
}

export function variantForPath(pathname: string): RasheedVariant {
  return isEmployerPath(pathname) ? "employer" : "candidate";
}

/**
 * The messages Rasheed may say in employer mode. The text lives in the i18n files under `rashidEmployer.<key>` (AR
 * and EN). They explain; they never decide. A test holds every message to saying that a person decides.
 */
export const EMPLOYER_MESSAGE_KEYS = ["ranking_note", "shortlist_note", "pool_note"] as const;
export type EmployerMessageKey = (typeof EMPLOYER_MESSAGE_KEYS)[number];

export const employerMessageI18nKey = (key: EmployerMessageKey) => `rashidEmployer.${key}`;

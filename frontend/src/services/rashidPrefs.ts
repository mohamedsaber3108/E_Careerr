import { apiRequest } from "./client";

/** The signed-in user's own Rashid choices and "what Rashid knows" (spec 11 task 7). */
export interface RashidPrefs {
  enabled: boolean;
  talkativeness: "silent" | "helpful" | "chatty";
  position: "start" | "end";
  size: "s" | "m" | "l";
  voice: boolean;
  dialect: "msa" | "egyptian" | "gulf";
  cosmetic_theme: string;
  muted_categories: string[];
}

export interface RashidKnowsRow {
  category: string;
  label_en: string;
  label_ar: string;
  purpose: string;
  consent_granted: boolean;
  /** an active rule reacts to this category right now */
  in_use: boolean;
  muted: boolean;
}

export interface RashidPrefsPayload {
  prefs: RashidPrefs;
  options: {
    talkativeness: string[];
    position: string[];
    size: string[];
    dialect: string[];
    cosmetic_themes: string[];
  };
  voice_available: boolean;
  reactions_enabled: boolean;
  knows: RashidKnowsRow[];
}

export const getRashidPrefs = () => apiRequest<RashidPrefsPayload>("/rashid/reactions/prefs/");
export const saveRashidPrefs = (changes: Partial<RashidPrefs>) =>
  apiRequest<RashidPrefsPayload>("/rashid/reactions/prefs/", { method: "PATCH", body: changes });

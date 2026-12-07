import { apiRequest } from "./client";

/** P01: console preferences saved per staff user (/admin-api/me/preferences/, switch admin_ui_preferences). */
export type ThemeChoice = "light" | "dark" | "night" | "system";

export interface ConsolePreferences {
  language: "en" | "ar" | null;
  theme: ThemeChoice | null;
  sidebar_collapsed: boolean | null;
}

const URL = "/admin-api/me/preferences/";

export const getPreferences = () => apiRequest<ConsolePreferences>(URL);
export const savePreferences = (body: Partial<{ language: "en" | "ar"; theme: ThemeChoice; sidebar_collapsed: boolean }>) =>
  apiRequest<ConsolePreferences>(URL, { method: "PUT", body });

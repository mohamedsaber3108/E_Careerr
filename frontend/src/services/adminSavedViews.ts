import { apiRequest } from "./client";

/** P01: server-side saved views per staff user per console module (/admin-api/saved-views/). */
export type ViewParams = Record<string, string | number | boolean | null>;

export interface SavedViewRow {
  uuid: string;
  module: string;
  name: string;
  params: ViewParams;
}

const A = "/admin-api/saved-views/";

export const listSavedViews = (module: string) =>
  apiRequest<{ results: SavedViewRow[] }>(A, { params: { module } });

export const createSavedView = (module: string, name: string, params: ViewParams) =>
  apiRequest<SavedViewRow>(A, { method: "POST", body: { module, name, params } });

export const deleteSavedView = (uuid: string) =>
  apiRequest<{ deleted: boolean }>(`${A}${uuid}/`, { method: "DELETE" });

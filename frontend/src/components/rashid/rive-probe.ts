import { RIVE_ASSET_URL, RIVE_MAX_BYTES } from "./rasheed-rive-contract";

export interface RiveProbe {
  ok: boolean;
  /** Why not, in words for the lab page and the console. Empty when ok. */
  reason: string;
}

let cached: Promise<RiveProbe> | null = null;

/**
 * Is there a usable `rasheed.riv`? A HEAD request: it must answer 200, must not be the single-page app's HTML
 * fallback, and (when the server says) must be under the size limit. One probe per page load. Any failure means
 * "not ready": the vector renderer stays. The file's contents are checked later, against the contract, once it opens.
 */
export function probeRiveAsset(fetchFn: typeof fetch = fetch): Promise<RiveProbe> {
  if (cached) return cached;
  cached = fetchFn(RIVE_ASSET_URL, { method: "HEAD" })
    .then((res): RiveProbe => {
      if (!res.ok) return { ok: false, reason: `the file answers ${res.status}` };
      const type = res.headers.get("content-type") ?? "";
      if (type.includes("text/html")) return { ok: false, reason: "the address returns a web page, not a Rive file" };
      const length = Number(res.headers.get("content-length") ?? "");
      if (Number.isFinite(length) && length > RIVE_MAX_BYTES) {
        return { ok: false, reason: `the file is ${Math.round(length / 1024)} KB, the limit is ${RIVE_MAX_BYTES / 1024} KB` };
      }
      return { ok: true, reason: "" };
    })
    .catch((): RiveProbe => ({ ok: false, reason: "the file could not be reached" }));
  return cached;
}

/** For tests and the lab page: forget the cached answer. */
export function resetRiveProbe(): void {
  cached = null;
}

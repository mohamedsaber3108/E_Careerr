import { useEffect, useState } from "react";
import { apiRequest } from "@/services/client";

export type CmsContent = Record<string, unknown>;
type Blocks = Record<string, CmsContent>;

const cache = new Map<string, Promise<Blocks>>();

/** Published CMS blocks of a page in one language (GET /core/cms/blocks/). Empty when the cms_console flag is off or the call fails. */
export function loadCmsBlocks(page: string, locale: "en" | "ar"): Promise<Blocks> {
  const k = `${page}:${locale}`;
  let p = cache.get(k);
  if (!p) {
    p = apiRequest<{ blocks?: Blocks }>(`/core/cms/blocks/?page=${encodeURIComponent(page)}&locale=${locale}`, { auth: false })
      .then((r) => r?.blocks ?? {})
      .catch(() => {
        cache.delete(k);
        return {} as Blocks;
      });
    cache.set(k, p);
  }
  return p;
}

/** For tests. */
export function resetCmsBlocksCache() {
  cache.clear();
}

export function useCmsBlocks(page: string, lang: string): Blocks {
  const [blocks, setBlocks] = useState<Blocks>({});
  const locale = lang === "ar" ? "ar" : "en";
  useEffect(() => {
    let alive = true;
    loadCmsBlocks(page, locale).then((b) => alive && setBlocks(b));
    return () => {
      alive = false;
    };
  }, [page, locale]);
  return blocks;
}

/** A non-empty string field of a block, or undefined so the caller keeps its built-in text. */
export function cmsText(blocks: Blocks, key: string, field: string): string | undefined {
  const v = blocks[key]?.[field];
  return typeof v === "string" && v.trim() ? v : undefined;
}

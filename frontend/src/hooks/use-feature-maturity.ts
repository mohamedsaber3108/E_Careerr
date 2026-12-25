import { useEffect, useState } from "react";
import { apiRequest } from "@/services/client";

export type Maturity = "concept" | "beta" | "live";
type MaturityMap = Record<string, Maturity>;
let cache: Promise<MaturityMap> | null = null;

/** Maturity of the features that are on for this visitor (GET /core/feature-maturity/). Empty when the call fails. */
export function loadFeatureMaturity(): Promise<MaturityMap> {
  if (!cache) {
    cache = Promise.resolve(apiRequest<MaturityMap>("/core/feature-maturity/", { auth: false })).catch(() => {
      cache = null;
      return {} as MaturityMap;
    });
  }
  return cache;
}

/** The maturity of one feature, or null while loading, when the feature is off, or when the call fails. */
export function useFeatureMaturity(key: string): Maturity | null {
  const [value, setValue] = useState<Maturity | null>(null);
  useEffect(() => {
    let alive = true;
    loadFeatureMaturity().then((m) => alive && setValue(m[key] ?? null));
    return () => {
      alive = false;
    };
  }, [key]);
  return value;
}

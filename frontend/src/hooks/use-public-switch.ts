import { useEffect, useState } from "react";
import { apiRequest } from "@/services/client";

type Switches = Record<string, boolean>;
let cache: Promise<Switches> | null = null;

/** Public on/off switches (GET /core/public-switches/). Off until the answer arrives and when the call fails. */
export function loadPublicSwitches(): Promise<Switches> {
  if (!cache) {
    cache = apiRequest<Switches>("/core/public-switches/", { auth: false }).catch(() => {
      cache = null;
      return {} as Switches;
    });
  }
  return cache;
}

export function usePublicSwitch(key: string): boolean {
  const [on, setOn] = useState(false);
  useEffect(() => {
    let alive = true;
    loadPublicSwitches().then((s) => alive && setOn(s[key] === true));
    return () => {
      alive = false;
    };
  }, [key]);
  return on;
}

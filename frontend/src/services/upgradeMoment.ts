import { apiRequest } from "@/services/client";

/**
 * Spec 14 E11: Rashid explains a plan limit (POST /rashid/upgrade-moment/, apps/rashid/upgrade_moment.py).
 * Only the feature key is sent; the numbers come from the server. 403 while the rashid_upgrade_moments switch is off.
 */
export interface UpgradeMoment {
  needed: boolean;
  text?: string;
}

export async function fetchUpgradeMoment(feature: string, lang: "ar" | "en"): Promise<UpgradeMoment> {
  const res = await apiRequest<UpgradeMoment | { data?: UpgradeMoment }>("/rashid/upgrade-moment/", {
    method: "POST",
    body: { feature, lang },
  });
  return ("data" in res && res.data ? res.data : res) as UpgradeMoment;
}

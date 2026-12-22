import { useEffect } from "react";
import { useLocation } from "react-router-dom";
import { variantForPath } from "./rasheed-modes";
import { useRasheed } from "./rasheed-state";

/**
 * Keeps Rasheed's outfit in step with the area of the site: the dark blazer in the employer area, the usual look
 * everywhere else (spec 11 R17). Renders nothing. Mounted once, inside the router.
 */
export function RasheedVariantSync() {
  const { pathname } = useLocation();
  const { setVariant } = useRasheed();
  useEffect(() => {
    setVariant(variantForPath(pathname));
  }, [pathname, setVariant]);
  return null;
}

export default RasheedVariantSync;

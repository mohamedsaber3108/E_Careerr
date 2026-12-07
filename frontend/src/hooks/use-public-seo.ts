import { useEffect } from "react";
import { useTheme } from "@/hooks/use-theme";
import {
  OG_IMAGE,
  PUBLIC_PAGE_SEO,
  SITE_NAME,
  alternateUrl,
  canonicalUrl,
  organizationJsonLd,
  type PublicPagePath,
} from "@/lib/public-seo";

const MARK = "data-public-seo";

type Restore = () => void;

function setMeta(attr: "name" | "property", key: string, content: string, undo: Restore[]) {
  let el = document.head.querySelector<HTMLMetaElement>(`meta[${attr}="${key}"]`);
  if (el) {
    const prev = el.getAttribute("content");
    el.setAttribute("content", content);
    undo.push(() => (prev === null ? el!.removeAttribute("content") : el!.setAttribute("content", prev)));
  } else {
    el = document.createElement("meta");
    el.setAttribute(attr, key);
    el.setAttribute("content", content);
    el.setAttribute(MARK, "1");
    document.head.appendChild(el);
    undo.push(() => el!.remove());
  }
}

function setLink(rel: string, href: string, undo: Restore[], hreflang?: string) {
  const sel = hreflang ? `link[rel="${rel}"][hreflang="${hreflang}"]` : `link[rel="${rel}"]`;
  let el = document.head.querySelector<HTMLLinkElement>(sel);
  if (el) {
    const prev = el.getAttribute("href");
    el.setAttribute("href", href);
    undo.push(() => (prev === null ? el!.removeAttribute("href") : el!.setAttribute("href", prev)));
  } else {
    el = document.createElement("link");
    el.setAttribute("rel", rel);
    if (hreflang) el.setAttribute("hreflang", hreflang);
    el.setAttribute("href", href);
    el.setAttribute(MARK, "1");
    document.head.appendChild(el);
    undo.push(() => el!.remove());
  }
}

/**
 * Unique title and description, canonical, hreflang alternates, Open Graph and Twitter tags for a public marketing
 * page, in the visitor's language. The Organization JSON-LD is added on "/" only. Everything is undone on unmount.
 */
export function usePublicPageSeo(path: PublicPagePath) {
  const { lang } = useTheme();
  const seo = PUBLIC_PAGE_SEO[path][lang === "ar" ? "ar" : "en"];

  useEffect(() => {
    const undo: Restore[] = [];
    const prevTitle = document.title;
    document.title = seo.title;
    undo.push(() => {
      document.title = prevTitle;
    });

    const url = canonicalUrl(path);
    setMeta("name", "description", seo.description, undo);
    setLink("canonical", url, undo);
    setLink("alternate", alternateUrl(path, "en"), undo, "en");
    setLink("alternate", alternateUrl(path, "ar"), undo, "ar");
    setLink("alternate", url, undo, "x-default");

    setMeta("property", "og:type", "website", undo);
    setMeta("property", "og:site_name", SITE_NAME, undo);
    setMeta("property", "og:title", seo.title, undo);
    setMeta("property", "og:description", seo.description, undo);
    setMeta("property", "og:url", url, undo);
    setMeta("property", "og:image", OG_IMAGE, undo);
    setMeta("property", "og:locale", lang === "ar" ? "ar_AR" : "en_US", undo);
    setMeta("property", "og:locale:alternate", lang === "ar" ? "en_US" : "ar_AR", undo);
    setMeta("name", "twitter:card", "summary_large_image", undo);
    setMeta("name", "twitter:title", seo.title, undo);
    setMeta("name", "twitter:description", seo.description, undo);
    setMeta("name", "twitter:image", OG_IMAGE, undo);

    if (path === "/") {
      const script = document.createElement("script");
      script.type = "application/ld+json";
      script.id = "org-jsonld";
      script.text = JSON.stringify(organizationJsonLd());
      document.head.querySelector("#org-jsonld")?.remove();
      document.head.appendChild(script);
      undo.push(() => script.remove());
    }

    return () => undo.reverse().forEach((fn) => fn());
  }, [path, lang, seo.title, seo.description]);
}

import { useEffect } from "react";

export function useBreadcrumbStructuredData(items: { name: string; url: string }[]) {
  useEffect(() => {
    if (!items.length) return;
    const jsonLd = {
      "@context": "https://schema.org",
      "@type": "BreadcrumbList",
      itemListElement: items.map((item, i) => ({
        "@type": "ListItem",
        position: i + 1,
        name: item.name,
        item: item.url,
      })),
    };
    const script = document.createElement("script");
    script.type = "application/ld+json";
    script.text = JSON.stringify(jsonLd);
    script.id = "breadcrumb-jsonld";
    document.head.querySelector("#breadcrumb-jsonld")?.remove();
    document.head.appendChild(script);
    return () => { document.head.querySelector("#breadcrumb-jsonld")?.remove(); };
  }, [JSON.stringify(items)]);
}

export function usePageMeta(title: string, description?: string) {
  useEffect(() => {
    const prev = document.title;
    document.title = title ? `${title} | USAM Career Compass` : "USAM Career Compass";
    const metaDesc = document.querySelector('meta[name="description"]');
    const prevDesc = metaDesc?.getAttribute("content") ?? "";
    if (description && metaDesc) metaDesc.setAttribute("content", description);
    return () => {
      document.title = prev;
      if (metaDesc) metaDesc.setAttribute("content", prevDesc);
    };
  }, [title, description]);
}

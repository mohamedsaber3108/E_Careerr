import { Fragment, useMemo, type ReactNode } from "react";

/** The only tags a job text may have; the server keeps the same list (scraper/pipeline/text.py KEEP). */
const KEEP = new Set(["p", "ul", "ol", "li", "strong", "em", "br", "h3", "h4"]);
const DROP = new Set(["script", "style", "iframe", "object", "template", "svg", "math"]);
const STYLE: Record<string, string> = {
  ul: "list-disc ps-5 space-y-1", ol: "list-decimal ps-5 space-y-1", h3: "font-semibold text-foreground pt-2", h4: "font-semibold text-foreground pt-1",
};

function render(node: Node, key: number): ReactNode {
  if (node.nodeType === Node.TEXT_NODE) return node.textContent;
  if (node.nodeType !== Node.ELEMENT_NODE) return null;
  const tag = (node as Element).tagName.toLowerCase();
  if (DROP.has(tag)) return null;
  if (tag === "br") return <br key={key} />;
  const children = Array.from(node.childNodes).map(render);
  if (!KEEP.has(tag)) return <Fragment key={key}>{children}</Fragment>;
  const Tag = tag as "p";
  return <Tag key={key} className={STYLE[tag]}>{children}</Tag>; // attributes are never copied
}

/**
 * A job text with its headings and lists. The tree is rebuilt from an inert document, tag by tag, so no markup from a
 * source reaches the page. Jobs collected before the layout was kept show as plain text.
 */
export function SafeJobText({ html, text }: { html?: string; text?: string }) {
  const body = useMemo(
    () => (html ? Array.from(new DOMParser().parseFromString(html, "text/html").body.childNodes).map(render) : null),
    [html],
  );
  const base = "text-body leading-[1.8] text-foreground/80 break-words";
  if (body) return <div dir="auto" className={`${base} space-y-3`}>{body}</div>;
  return <p dir="auto" className={`${base} whitespace-pre-line`}>{text}</p>;
}

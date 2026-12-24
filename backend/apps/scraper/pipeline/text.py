"""Job text as the platform keeps it: a small safe HTML set for the page, and plain text for search, AI and email."""
from __future__ import annotations

import html
import re

import nh3

KEEP = {"p", "ul", "ol", "li", "strong", "em", "br", "h3", "h4"}
_RENAME = {"h1": "h3", "h2": "h3", "h5": "h4", "h6": "h4", "b": "strong", "i": "em", "div": "p"}
_BLOCK_END = re.compile(r"</(?:p|li|h3|h4|ul|ol)>|<br\s*/?>", re.IGNORECASE)


def _decode(raw: str) -> str:
    text = raw or ""
    for _ in range(3):  # Greenhouse encodes the whole document, sometimes twice
        decoded = html.unescape(text)
        if decoded == text:
            break
        text = decoded
    return text


def to_safe_html(raw: str) -> str:
    text = _decode(raw)
    for old, new in _RENAME.items():
        text = re.sub(rf"<(/?){old}(?=[\s>/])[^>]*>", rf"<\1{new}>", text, flags=re.IGNORECASE)
    clean = nh3.clean(text, tags=KEEP, attributes={}, clean_content_tags={"script", "style"}, link_rel=None)
    return re.sub(r"<p>(?:\s|&nbsp;|\u00a0)*</p>", "", clean).strip()


def to_plain(raw: str) -> str:
    text = _BLOCK_END.sub("\n", to_safe_html(raw))
    text = html.unescape(nh3.clean(text, tags=set())).replace("\u00a0", " ")
    return re.sub(r"[ \t]+", " ", re.sub(r"\s*\n\s*", "\n", text)).strip()

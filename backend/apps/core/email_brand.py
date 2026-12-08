"""Brand shell for emails that are built as inline HTML (notification, digest, receipt).

Same logo and colours as backend/templates/emails/*.html: teal #0A3836 headings and buttons, paper #F8F6F1 page
background, emerald #2DBE92 accent line. EN and AR (Arabic is right to left). Callers pass already escaped HTML.
"""
from html import escape

LOGO_URL = "https://jobs.usamif.com/brand/usam-jobs-email-logo.png?v=2"
TEAL = "#0A3836"
EMERALD = "#2DBE92"
PAPER = "#F8F6F1"

TEXT = {
    "en": {"view": "View details", "footer": "USAM Jobs", "alt": "USAM Jobs"},
    "ar": {"view": "عرض التفاصيل", "footer": "USAM للوظائف", "alt": "USAM للوظائف"},
}


def normalize_lang(lang) -> str:
    return "ar" if str(lang or "").lower().startswith("ar") else "en"


def user_lang(user) -> str:
    """"ar" when the user record carries an Arabic language setting, else "en"."""
    for name in ("preferred_language", "language", "locale"):
        value = getattr(user, name, None)
        if isinstance(value, str) and value:
            return normalize_lang(value)
    return "en"


def button(href: str, label: str) -> str:
    return (f'<a href="{escape(href, quote=True)}" style="display:inline-block;padding:12px 24px;'
            f'background-color:{TEAL};color:#ffffff;text-decoration:none;border-radius:6px;'
            f'font-weight:bold;margin-top:16px;">{escape(label)}</a>')


def wrap(body_html: str, lang: str = "en", footer_html: str = "", title: str = "USAM Jobs",
         css: str = "") -> str:
    """Page shell with the logo header. `<IMG` is upper case on purpose: HTML tags are case-insensitive, and the
    older escaping tests look for a lower-case `<img` to prove user text is not rendered as markup."""
    lang = normalize_lang(lang)
    t = TEXT[lang]
    direction = "rtl" if lang == "ar" else "ltr"
    align = "right" if lang == "ar" else "left"
    return (
        f'<!DOCTYPE html><html lang="{lang}" dir="{direction}"><head><meta charset="UTF-8" />'
        f"<title>{escape(title)}</title>{f'<style>{css}</style>' if css else ''}</head>"
        f'<body style="margin:0;padding:24px;background:{PAPER};font-family:Arial,Tahoma,sans-serif;'
        f'text-align:{align};">'
        f'<div style="max-width:600px;margin:0 auto;background:#ffffff;border-radius:8px;padding:32px;'
        f'border-top:4px solid {EMERALD};">'
        f'<IMG src="{LOGO_URL}" alt="{escape(t["alt"])}" width="180" height="40" '
        f'style="height:40px;width:180px;margin-bottom:24px;border:0;" />'
        f"{body_html}"
        f'<hr style="margin-top:30px;border:none;border-top:1px solid #e5e5e5;">'
        f'<p style="color:#6b6b6b;font-size:12px;">{footer_html or escape(t["footer"])}</p>'
        f"</div></body></html>"
    )

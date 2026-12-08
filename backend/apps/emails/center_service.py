"""Email & Invitations Center: the rules. Pages in admin_center.py call these functions and nothing else writes.

Reused, not rebuilt: apps.emails.policy (suppression, unsubscribe, consent), apps.legal (marketing consent and the
legal entity), apps.outreach.OutreachSuppression (the one suppression list), apps.analytics.segments (user audiences),
apps.intelligence.gateway (the one AI path), apps.core.approvals (second person for big sends) and the grant service of
apps.payments (plan grants on accepted invitations).
"""
from __future__ import annotations

import csv
import html
import io
import json
import logging
import re
import secrets
import smtplib
from dataclasses import dataclass
from datetime import timedelta
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from urllib.parse import quote

from django.conf import settings
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from .models_center import (
    CenterCampaign, CenterInvitation, CenterRecipient, CenterTemplate, ContactImportBatch, EmailContact,
    EmailProviderConfig,
)

logger = logging.getLogger(__name__)

VARIABLES = ("name", "first_name", "signup_link", "unsubscribe_link")
_VAR = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
MAX_ROWS = 5000
MAX_AUDIENCE = 50000
INVITE_DAYS = 14
UNSUB_SALT = "emails.center.unsubscribe"
INVITE_SALT = "emails.center.invite"
UNSUB_MAX_AGE = 60 * 60 * 24 * 365
APPROVAL_ACTION = "email_center.campaign_send"


class CenterError(ValueError):
    """A message for the person using the page (already translated)."""


# ── templates ────────────────────────────────────────────────────────────────────────────────────────
def unknown_variables(*texts: str) -> list[str]:
    seen = []
    for text in texts:
        for var in _VAR.findall(text or ""):
            if var not in VARIABLES and var not in seen:
                seen.append(var)
    return seen


def check_variables(*texts: str) -> None:
    bad = unknown_variables(*texts)
    if bad:
        raise CenterError(_("Unknown variable: %(v)s. Allowed: %(ok)s.") % {
            "v": ", ".join("{%s}" % b for b in bad), "ok": ", ".join("{%s}" % v for v in VARIABLES)})


def clean_template_fields(data: dict) -> dict:
    out = {}
    for key, limit in (("name", 120), ("subject_en", 200), ("subject_ar", 200), ("body_en", 8000), ("body_ar", 8000)):
        out[key] = str(data.get(key) or "").strip()[:limit]
    if not out["name"]:
        raise CenterError(_("A name is required."))
    if not ((out["subject_en"] and out["body_en"]) or (out["subject_ar"] and out["body_ar"])):
        raise CenterError(_("Write a subject and a body in at least one language."))
    check_variables(*(out[k] for k in out if k != "name"))
    return out


SAMPLE = {"en": {"name": "Sara Ahmed", "first_name": "Sara"}, "ar": {"name": "سارة أحمد", "first_name": "سارة"}}


def _paragraphs(text: str) -> str:
    parts = [p for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    return "".join("<p>%s</p>" % html.escape(p).replace("\n", "<br>") for p in parts)


def _fill(text: str, values: dict, *, escape: bool) -> str:
    def sub(m):
        v = values.get(m.group(1), "")
        return html.escape(v) if escape else v
    return _VAR.sub(sub, text)


def legal_footer() -> tuple[str, str] | None:
    """(name, address) of the legal entity, or None when it is not filled in yet."""
    from apps.legal.models import LegalEntityConfig

    cfg = LegalEntityConfig.objects.first()
    if cfg and cfg.legal_entity_name.strip() and cfg.registered_address.strip():
        return cfg.legal_entity_name.strip(), cfg.registered_address.strip()
    return None


def pick_language(campaign_language: str, template: CenterTemplate, person_language: str) -> str:
    want = person_language if campaign_language == "auto" else campaign_language
    have = {"en": bool(template.subject_en and template.body_en), "ar": bool(template.subject_ar and template.body_ar)}
    if have.get(want):
        return want
    return "en" if have["en"] else "ar"


def render_message(template: CenterTemplate, lang: str, *, name: str, signup_link: str, unsubscribe_link: str,
                   footer: tuple[str, str] | None, pixel_url: str = "", sample: bool = False) -> tuple[str, str, str]:
    """(subject, html, text). Values are HTML-escaped in the HTML part; Arabic gets dir=rtl."""
    subject_t, body_t = (template.subject_ar, template.body_ar) if lang == "ar" else (template.subject_en, template.body_en)
    first = (name or "").split(" ")[0] if name else ""
    values = {"name": name or first or "", "first_name": first or name or "",
              "signup_link": signup_link, "unsubscribe_link": unsubscribe_link}
    subject = " ".join(_fill(subject_t, values, escape=False).split())
    body_html = _fill(_paragraphs(body_t), {k: v for k, v in values.items()}, escape=True)
    # links in the body become real links
    for key in ("signup_link", "unsubscribe_link"):
        link = html.escape(values[key])
        body_html = body_html.replace(link, f'<a href="{link}">{link}</a>')
    body_text = _fill(body_t, values, escape=False)
    d, align = ("rtl", "right") if lang == "ar" else ("ltr", "left")
    unsub_label = _("Unsubscribe") if lang != "ar" else "إلغاء الاشتراك"
    foot_html = foot_text = ""
    if footer:
        foot_html = "<br>".join(html.escape(x) for x in (footer[0], *footer[1].splitlines()))
        foot_text = footer[0] + "\n" + footer[1]
    pix = f'<img src="{html.escape(pixel_url)}" width="1" height="1" alt="" style="display:none">' if pixel_url else ""
    page = (f'<div dir="{d}" lang="{lang}" style="font-family:Inter,Cairo,sans-serif;max-width:560px;text-align:{align}">'
            f'{body_html}<hr><p style="font-size:12px;color:#666">{foot_html}<br>'
            f'<a href="{html.escape(unsubscribe_link)}">{unsub_label}</a></p>{pix}</div>')
    text = f"{body_text}\n\n--\n{foot_text}\n{unsub_label}: {unsubscribe_link}\n"
    return (("[TEST] " + subject) if sample else subject), page, text


def preview(template: CenterTemplate, lang: str) -> dict:
    s = SAMPLE[lang]
    subject, page, text = render_message(
        template, lang, name=s["name"], signup_link=_site() + "/login", unsubscribe_link=_site() + "/emails/unsubscribe/sample/",
        footer=legal_footer() or (_("[Company name not set]"), _("[Address not set]")), sample=False)
    return {"subject": subject, "html": page, "text": text, "lang": lang}


def _site() -> str:
    return settings.FRONTEND_URL.rstrip("/")


# ── approval of templates ──────────────────────────────────────────────────────────────────────────
def approve_template(template: CenterTemplate, user, note: str, request=None) -> None:
    from apps.core.audit import record_strict

    note = (note or "").strip()
    if not note:
        raise CenterError(_("A reason is required."))
    if template.status == CenterTemplate.APPROVED:
        raise CenterError(_("This template is already approved."))
    check_variables(template.subject_en, template.subject_ar, template.body_en, template.body_ar)
    with transaction.atomic():
        template.status, template.approved_by, template.approved_at = CenterTemplate.APPROVED, user, timezone.now()
        template.approval_note = note[:300]
        template.save(update_fields=["status", "approved_by", "approved_at", "approval_note", "updated_at"])
        record_strict(request=request, actor=user, action="email_center.template_approve",
                      target=f"email-template:{template.pk}", result="allowed", reason=note[:500],
                      after={"ai_draft": template.is_ai_draft})


# ── contacts ──────────────────────────────────────────────────────────────────────────────────────
def is_suppressed(email: str) -> bool:
    from apps.outreach.models import OutreachSuppression

    return OutreachSuppression.objects.filter(email__iexact=email).exists()


def suppress(email: str, reason: str, detail: str = "") -> None:
    from apps.outreach.models import OutreachSuppression

    OutreachSuppression.objects.get_or_create(email=email.strip().lower(), defaults={"reason": reason, "detail": detail[:500]})


def _mx_ok(domain: str) -> bool:
    try:
        import dns.resolver

        dns.resolver.resolve(domain, "MX", lifetime=3)
        return True
    except Exception:
        return False


def check_address(raw: str) -> str:
    """Lower-cased address or CenterError."""
    email = (raw or "").strip().strip("<>").lower()
    if not email or len(email) > 254:
        raise CenterError(_("Not a valid email address."))
    try:
        validate_email(email)
    except ValidationError:
        raise CenterError(_("Not a valid email address."))
    if getattr(settings, "EMAIL_CENTER_CHECK_MX", False) and not _mx_ok(email.rsplit("@", 1)[1]):
        raise CenterError(_("The domain has no mail server."))
    return email


def _tags(value) -> list[str]:
    if isinstance(value, str):
        value = re.split(r"[;,|]", value)
    return sorted({str(t).strip().lower()[:40] for t in (value or []) if str(t).strip()})


def _lang(value) -> str:
    v = str(value or "").strip().lower()
    return "ar" if v in ("ar", "arabic", "عربي", "ar-eg") else "en"


def parse_paste(text: str) -> list[dict]:
    rows = []
    for n, line in enumerate((text or "").splitlines(), start=1):
        for part in re.split(r"[,;\t]", line):
            if part.strip():
                rows.append({"line": n, "email": part, "name": "", "language": "en", "tags": ""})
    return rows


def parse_file(upload) -> list[dict]:
    """CSV or XLSX with the columns email, name, language, tags (header row required)."""
    fname = (getattr(upload, "name", "") or "").lower()
    data = upload.read()
    if len(data) > 5 * 1024 * 1024:
        raise CenterError(_("The file is larger than 5 MB."))
    if fname.endswith(".xlsx"):
        from openpyxl import load_workbook

        ws = load_workbook(io.BytesIO(data), read_only=True, data_only=True).active
        table = [["" if c is None else str(c) for c in r] for r in ws.iter_rows(values_only=True)]
    elif fname.endswith((".csv", ".txt")):
        text = data.decode("utf-8-sig", errors="replace")
        table = list(csv.reader(io.StringIO(text)))
    else:
        raise CenterError(_("Upload a .csv or .xlsx file."))
    if not table:
        raise CenterError(_("The file is empty."))
    head = [h.strip().lower() for h in table[0]]
    if "email" not in head:
        raise CenterError(_("The first row must name the columns, with at least: email."))
    idx = {k: head.index(k) for k in ("email", "name", "language", "tags") if k in head}
    rows = []
    for n, r in enumerate(table[1:], start=2):
        if not any(c.strip() for c in r):
            continue
        get = lambda k: (r[idx[k]] if k in idx and idx[k] < len(r) else "")  # noqa: E731
        rows.append({"line": n, "email": get("email"), "name": get("name"), "language": get("language"),
                     "tags": get("tags")})
    return rows


def build_preview(rows: list[dict], *, user, filename: str = "", tags=(), source: str = "",
                  consent: bool = False) -> ContactImportBatch:
    if len(rows) > MAX_ROWS:
        raise CenterError(_("At most %(n)s rows at a time.") % {"n": MAX_ROWS})
    existing = set(EmailContact.objects.values_list("email", flat=True))
    seen, good, errors, dup = set(), [], [], 0
    for r in rows:
        try:
            email = check_address(r["email"])
        except CenterError as exc:
            errors.append({"line": r["line"], "value": str(r["email"])[:80], "reason": str(exc)})
            continue
        if email in seen or email in existing:
            dup += 1
            continue
        if is_suppressed(email):
            errors.append({"line": r["line"], "value": email, "reason": _("On the suppression list.")})
            continue
        seen.add(email)
        good.append({"email": email, "name": str(r.get("name") or "").strip()[:150], "language": _lang(r.get("language")),
                     "tags": _tags(r.get("tags"))})
    return ContactImportBatch.objects.create(
        rows=good, errors=errors[:500], duplicates=dup, tags=_tags(list(tags)), source=source[:120],
        consent_given=consent, created_by=user, filename=filename[:200])


def commit_batch(batch: ContactImportBatch, user, request=None) -> int:
    from apps.core.audit import record_strict

    if batch.status != ContactImportBatch.PREVIEWED:
        raise CenterError(_("This import was already handled."))
    now = timezone.now()
    added = 0
    with transaction.atomic():
        for r in batch.rows:
            email = r["email"]
            if EmailContact.objects.filter(email=email).exists() or is_suppressed(email):
                continue
            EmailContact.objects.create(
                email=email, name=r["name"], language=r["language"], tags=sorted(set(r["tags"]) | set(batch.tags)),
                source=batch.source or (batch.filename or "import"), consent_given=batch.consent_given,
                consent_at=now if batch.consent_given else None, consent_note=f"import #{batch.pk}",
                created_by=user)
            added += 1
        batch.status, batch.added = ContactImportBatch.COMMITTED, added
        batch.save(update_fields=["status", "added"])
        record_strict(request=request, actor=user, action="email_center.contacts_import", target=f"contact-import:{batch.pk}",
                      result="allowed", after={"added": added, "errors": len(batch.errors), "duplicates": batch.duplicates})
    return added


def add_contact(email: str, *, name="", language="en", tags=(), source="", consent=False, user=None, request=None):
    from apps.core.audit import record_strict

    addr = check_address(email)
    if is_suppressed(addr):
        raise CenterError(_("This address is on the suppression list."))
    if EmailContact.objects.filter(email=addr).exists():
        raise CenterError(_("This contact exists already."))
    with transaction.atomic():
        c = EmailContact.objects.create(
            email=addr, name=name.strip()[:150], language=_lang(language), tags=_tags(tags),
            source=(source or "manual")[:120], consent_given=consent, consent_at=timezone.now() if consent else None,
            consent_note="added by staff", created_by=user)
        record_strict(request=request, actor=user, action="email_center.contact_add", target=f"email-contact:{c.pk}",
                      result="allowed", after={"consent": consent})
    return c


# ── audience ────────────────────────────────────────────────────────────────────────────────────────
def audience_rows(campaign: CenterCampaign) -> list[dict]:
    """People the campaign may reach now: tagged contacts with consent and users in the saved segment with marketing
    consent. Suppressed addresses never appear. One row per address."""
    from apps.outreach.models import OutreachSuppression

    wanted = set(_tags(campaign.audience_tags))
    rows: dict[str, dict] = {}
    if wanted:
        for c in EmailContact.objects.filter(status=EmailContact.ACTIVE, consent_given=True).iterator():
            if wanted & set(c.tags or []):
                rows[c.email] = {"email": c.email, "name": c.name, "language": c.language, "contact": c, "user": None}
    if campaign.segment_id:
        from apps.analytics import segments
        from apps.legal.services import can_send_marketing

        qs = segments.queryset(campaign.segment.definition).filter(is_active=True, is_deleted=False).exclude(email="")
        for u in qs.order_by("pk").distinct()[:MAX_AUDIENCE]:
            email = u.email.strip().lower()
            if email in rows or not can_send_marketing(u, "email"):
                continue
            rows[email] = {"email": email, "name": u.get_full_name() or "", "language": "en", "contact": None, "user": u}
    if rows:
        from django.db.models.functions import Lower

        keys = list(rows)
        for i in range(0, len(keys), 500):
            for e in (OutreachSuppression.objects.annotate(low=Lower("email")).filter(low__in=keys[i:i + 500])
                      .values_list("low", flat=True)):
                rows.pop(e, None)
    return list(rows.values())


def audience_count(campaign: CenterCampaign) -> int:
    return len(audience_rows(campaign))


# ── providers ─────────────────────────────────────────────────────────────────────────────────────────
@dataclass
class Provider:
    kind: str                 # ses | smtp | env
    from_email: str
    from_name: str
    reply_to: str
    daily_cap: int
    cfg: EmailProviderConfig | None = None

    @property
    def source(self) -> str:
        return "admin" if self.cfg else "env"


def providers() -> list[Provider]:
    out = []
    for cfg in EmailProviderConfig.objects.filter(is_active=True).exclude(from_email="").order_by("priority", "kind"):
        out.append(Provider(cfg.kind, cfg.from_email, cfg.from_name, cfg.reply_to, cfg.daily_cap, cfg))
    if not out:  # environment fallback: Django's own mail settings (EMAIL_*, DEFAULT_FROM_EMAIL)
        sender = getattr(settings, "DEFAULT_FROM_EMAIL", "") or ""
        if sender:
            out.append(Provider("env", sender, "", "", int(getattr(settings, "EMAIL_CENTER_ENV_DAILY_CAP", 500))))
    return out


def sent_today(kind: str) -> int:
    start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    return CenterRecipient.objects.filter(provider=kind, status=CenterRecipient.SENT, sent_at__gte=start).count()


def _secrets_of(prov: Provider) -> tuple:
    return (prov.cfg.access_id_enc, prov.cfg.secret_enc) if prov.cfg else ()


def _scrub(text, prov: Provider) -> str:
    from apps.intelligence.gateway.sanitize import scrub

    return scrub(text, tuple(s for s in _secrets_of(prov) if s), limit=300)


def build_mime(prov: Provider, to: str, subject: str, html_body: str, text_body: str, headers: dict) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = formataddr((prov.from_name, prov.from_email)) if prov.from_name else prov.from_email
    msg["To"] = to
    msg["Subject"] = subject
    if prov.reply_to:
        msg["Reply-To"] = prov.reply_to
    msg["Message-ID"] = make_msgid(domain=(prov.from_email.rsplit("@", 1)[-1] or "localhost"))
    for k, v in headers.items():
        msg[k] = v
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")
    return msg


def transmit(prov: Provider, msg: EmailMessage) -> str:
    """Send one built message. Returns the provider's message id. Raises on failure."""
    to = msg["To"]
    if prov.kind == EmailProviderConfig.SES:
        import boto3

        cfg = prov.cfg
        kw = {"region_name": cfg.ses_region or getattr(settings, "AWS_DEFAULT_REGION", "us-east-1")}
        if cfg.access_id_enc and cfg.secret_enc:
            kw.update(aws_access_key_id=cfg.access_id_enc, aws_secret_access_key=cfg.secret_enc)
        client = boto3.client("sesv2", **kw)
        args = {"FromEmailAddress": msg["From"], "Destination": {"ToAddresses": [to]},
                "Content": {"Raw": {"Data": msg.as_bytes()}}}
        conf_set = getattr(settings, "EMAIL_CENTER_SES_CONFIGURATION_SET", "")
        if conf_set:
            args["ConfigurationSetName"] = conf_set
        return str(client.send_email(**args)["MessageId"])
    if prov.kind == EmailProviderConfig.SMTP:
        cfg = prov.cfg
        with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=20) as server:
            if cfg.smtp_use_tls:
                server.starttls()
            if cfg.access_id_enc:
                server.login(cfg.access_id_enc, cfg.secret_enc)
            server.send_message(msg)
        return str(msg["Message-ID"])
    from django.core.mail import EmailMultiAlternatives

    mail = EmailMultiAlternatives(msg["Subject"], msg.get_body(("plain",)).get_content(), prov.from_email, [to],
                                  headers={k: v for k, v in msg.items() if k.startswith("List-")})
    mail.attach_alternative(msg.get_body(("html",)).get_content(), "text/html")
    mail.send()
    return str(msg["Message-ID"])


def send_test(user, request=None) -> tuple[bool, str, str]:
    """One test mail to the signed-in admin through the first provider with room. (ok, provider, note)."""
    from apps.core.audit import record_strict

    if not user.email:
        raise CenterError(_("Your account has no email address."))
    provs = [p for p in providers() if sent_today(p.kind) < p.daily_cap]
    if not provs:
        raise CenterError(_("No sending provider is set up."))
    prov = provs[0]
    unsub = _site() + "/emails/unsubscribe/test/"
    msg = build_mime(prov, user.email, "[TEST] USAM Career email center",
                     "<p>This is a test message from the USAM Career email center.</p>",
                     "This is a test message from the USAM Career email center.",
                     {"List-Unsubscribe": f"<{unsub}>"})
    ok, note = True, ""
    try:
        transmit(prov, msg)
    except Exception as exc:  # the page shows the cleaned text, never a credential
        ok, note = False, _scrub(f"{type(exc).__name__}: {exc}", prov)
    if prov.cfg:
        prov.cfg.last_test_at, prov.cfg.last_test_ok, prov.cfg.last_test_note = timezone.now(), ok, note[:300]
        prov.cfg.save(update_fields=["last_test_at", "last_test_ok", "last_test_note"])
    record_strict(request=request, actor=user, action="email_center.test_send", target=f"email-provider:{prov.kind}",
                  result="allowed" if ok else "failed", reason=note[:300])
    return ok, prov.kind, note


def save_provider(user, kind: str, data: dict, request=None) -> EmailProviderConfig:
    """Credentials are write-only: blank keeps the stored value; the page never reads one back."""
    from apps.core.audit import record_strict

    if kind not in (EmailProviderConfig.SES, EmailProviderConfig.SMTP):
        raise CenterError(_("Unknown provider."))
    from_email = check_address(data.get("from_email", "")) if data.get("from_email") else ""
    reply_to = check_address(data["reply_to"]) if data.get("reply_to") else ""
    try:
        cap = int(data.get("daily_cap") or 500)
        prio = int(data.get("priority") or 1)
        port = int(data.get("smtp_port") or 587)
    except ValueError:
        raise CenterError(_("Enter whole numbers for the limits."))
    if not (1 <= cap <= 1_000_000 and 1 <= prio <= 9 and 1 <= port <= 65535):
        raise CenterError(_("A number is out of range."))
    active = bool(data.get("is_active"))
    if active and not from_email:
        raise CenterError(_("A from address is required to switch a provider on."))
    cfg = EmailProviderConfig.objects.filter(kind=kind).first() or EmailProviderConfig(kind=kind)
    before = {"active": cfg.is_active, "priority": cfg.priority, "from": cfg.from_email, "last4": cfg.secret_last4}
    cfg.from_email, cfg.reply_to, cfg.daily_cap, cfg.priority, cfg.is_active = from_email, reply_to, cap, prio, active
    cfg.from_name = str(data.get("from_name") or "").strip()[:100]
    if kind == EmailProviderConfig.SES:
        cfg.ses_region = str(data.get("ses_region") or "").strip()[:30]
    else:
        cfg.smtp_host = str(data.get("smtp_host") or "").strip()[:200]
        cfg.smtp_port, cfg.smtp_use_tls = port, bool(data.get("smtp_use_tls"))
        if active and not cfg.smtp_host:
            raise CenterError(_("An SMTP host is required."))
    new_id, new_secret = str(data.get("access_id") or "").strip(), str(data.get("secret") or "").strip()
    if new_id:
        cfg.access_id_enc = new_id
    if new_secret:
        cfg.secret_enc, cfg.secret_last4 = new_secret, new_secret[-4:]
    cfg.updated_by = user
    with transaction.atomic():
        cfg.save()
        record_strict(request=request, actor=user, action="email_center.provider_save", target=f"email-provider:{kind}",
                      result="allowed", before=before,
                      after={"active": cfg.is_active, "priority": cfg.priority, "from": cfg.from_email,
                             "last4": cfg.secret_last4, "credentials_changed": bool(new_id or new_secret)})
    return cfg


# ── sending ───────────────────────────────────────────────────────────────────────────────────────────
def unsubscribe_token(rec: CenterRecipient) -> str:
    return signing.TimestampSigner(salt=UNSUB_SALT).sign(str(rec.tracking_id))


def unsubscribe_url(rec: CenterRecipient) -> str:
    from .service import email_service

    return f"{email_service.tracking_domain.rstrip('/')}/emails/u/{unsubscribe_token(rec)}/"


def _tracked(rec: CenterRecipient, url: str) -> str:
    """Click redirect of the existing tracker, only for addresses it accepts (it refuses other hosts)."""
    from .service import email_service
    from .views import TrackClickView

    if TrackClickView()._is_safe_url(url):
        return f"{email_service.tracking_domain.rstrip('/')}/emails/click/{rec.tracking_id}/?url={quote(url, safe='')}"
    return url


def signup_url(email: str = "", invite: str = "") -> str:
    q = []
    if invite:
        q.append("invite=" + quote(invite))
    if email:
        q.append("email=" + quote(email))
    return _site() + "/login" + ("?" + "&".join(q) if q else "")


def _eligibility(rec: CenterRecipient, *, marketing: bool) -> str:
    """'' when the mail may go, else a short reason. Checked again at the moment of sending."""
    if is_suppressed(rec.email):
        return "suppressed"
    if rec.contact_id:
        c = rec.contact
        if c.status != EmailContact.ACTIVE:
            return "unsubscribed"
        if marketing and not c.consent_given:
            return "no_consent"
    if rec.user_id:
        u = rec.user
        if not u.is_active or getattr(u, "is_deleted", False):
            return "inactive_account"
        from . import policy

        blocked = policy.blocked_reason(u, rec.email, "campaign" if marketing else "campaign_transactional")
        if blocked:
            return "cap" if blocked == "rate_cap" else blocked
    return ""


def deliver(rec: CenterRecipient, template: CenterTemplate, *, language_mode: str, footer, invite_link: str = "",
            marketing: bool = True) -> str:
    """Send to one recipient. Returns sent | failed | skipped | wait (no provider has room: stop the batch)."""
    from .models_center import CenterRecipient as R

    rec.refresh_from_db()
    if rec.status != R.PENDING:
        return rec.status
    reason = _eligibility(rec, marketing=marketing)
    if reason:
        rec.status, rec.reason = R.SKIPPED, reason
        rec.save(update_fields=["status", "reason"])
        return "skipped"
    room = [p for p in providers() if sent_today(p.kind) < p.daily_cap]
    if not room:
        return "wait"
    from .service import email_service

    lang = pick_language(language_mode, template, rec.language)
    link = _tracked(rec, invite_link or signup_url(rec.email))
    unsub = unsubscribe_url(rec)
    pixel = f"{email_service.tracking_domain.rstrip('/')}/emails/track/{rec.tracking_id}/"
    from . import policy

    subject, page, text = render_message(template, lang, name=rec.name, signup_link=link, unsubscribe_link=unsub,
                                         footer=footer, pixel_url=pixel)
    subject = policy.clean_subject(subject, rec.email)
    headers = {"List-Unsubscribe": f"<{unsub}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
    last = ""
    for prov in room:
        msg = build_mime(prov, rec.email, subject, page, text, headers)
        try:
            mid = transmit(prov, msg)
        except smtplib.SMTPRecipientsRefused as exc:  # best-effort SMTP bounce: a 5xx refusal suppresses the address
            codes = [c for c, _m in exc.recipients.values()]
            if codes and all(500 <= int(c) < 600 for c in codes):
                suppress(rec.email, "bounce", "smtp refused")
                EmailContact.objects.filter(email=rec.email).update(status=EmailContact.BOUNCED)
                rec.status, rec.reason, rec.bounced_at, rec.provider = R.FAILED, "rejected", timezone.now(), prov.kind
                rec.save(update_fields=["status", "reason", "bounced_at", "provider"])
                return "failed"
            last = _scrub(f"SMTPRecipientsRefused", prov)
            continue
        except Exception as exc:
            last = _scrub(f"{type(exc).__name__}: {exc}", prov)
            logger.warning("email_center send failed provider=%s", prov.kind)
            continue
        rec.status, rec.provider, rec.message_id, rec.sent_at = R.SENT, prov.kind, mid[:200], timezone.now()
        rec.save(update_fields=["status", "provider", "message_id", "sent_at"])
        return "sent"
    rec.status, rec.reason = R.FAILED, ("send_failed: " + last)[:60]
    rec.save(update_fields=["status", "reason"])
    return "failed"


# ── campaigns ─────────────────────────────────────────────────────────────────────────────────────────
def approval_threshold() -> int:
    return int(getattr(settings, "EMAIL_CENTER_APPROVAL_THRESHOLD", 100))


def create_campaign(user, data: dict, request=None) -> CenterCampaign:
    from apps.core.audit import record_strict

    name = str(data.get("name") or "").strip()[:150]
    template = CenterTemplate.objects.filter(pk=data.get("template") or 0).first()
    if not name or template is None:
        raise CenterError(_("A name and a template are required."))
    lang = data.get("language") or "auto"
    if lang not in ("auto", "en", "ar"):
        raise CenterError(_("Choose a language."))
    if lang in ("en", "ar") and not (getattr(template, f"subject_{lang}") and getattr(template, f"body_{lang}")):
        raise CenterError(_("This template has no text in the chosen language."))
    tags = _tags(data.get("tags") or "")
    seg = None
    if data.get("segment"):
        from apps.analytics.models import Segment

        seg = Segment.objects.filter(pk=data["segment"]).first()
        if seg is None:
            raise CenterError(_("The saved segment does not exist."))
    if not tags and seg is None:
        raise CenterError(_("Choose contact tags or a saved user segment."))
    try:
        per_min = int(data.get("per_minute") or 60)
    except ValueError:
        raise CenterError(_("Enter a whole number for the rate."))
    if not 1 <= per_min <= 10000:
        raise CenterError(_("The rate must be between 1 and 10000 per minute."))
    when = data.get("scheduled_at")
    if when and when <= timezone.now():
        raise CenterError(_("Schedule a time in the future."))
    with transaction.atomic():
        c = CenterCampaign.objects.create(name=name, template=template, language=lang, audience_tags=tags, segment=seg,
                                          per_minute=per_min, scheduled_at=when or None, created_by=user)
        record_strict(request=request, actor=user, action="email_center.campaign_create", target=f"email-campaign:{c.pk}",
                      result="allowed", after={"template": template.pk, "tags": tags, "segment": seg.pk if seg else None})
    return c


def _go(campaign: CenterCampaign) -> None:
    if campaign.scheduled_at and campaign.scheduled_at > timezone.now():
        campaign.status = CenterCampaign.SCHEDULED
    else:
        campaign.status, campaign.started_at = CenterCampaign.SENDING, timezone.now()
    campaign.save(update_fields=["status", "started_at"])


def launch(campaign: CenterCampaign, user, confirm_count, request=None) -> CenterCampaign:
    """Freeze the audience, then send (small audience) or ask a second person (large audience)."""
    from apps.core import approvals
    from apps.core.audit import record_strict

    if campaign.status != CenterCampaign.DRAFT:
        raise CenterError(_("Only a draft campaign can be started."))
    if campaign.template.status != CenterTemplate.APPROVED:
        raise CenterError(_("The template must be approved before it is sent."))
    if legal_footer() is None:
        raise CenterError(_("Fill in the company name and address under Legal entity before sending marketing email."))
    if not providers():
        raise CenterError(_("No sending provider is set up."))
    rows = audience_rows(campaign)
    if not rows:
        raise CenterError(_("The audience is empty."))
    try:
        ok = int(confirm_count) == len(rows)
    except (TypeError, ValueError):
        ok = False
    if not ok:
        raise CenterError(_("Type the audience size shown to confirm (%(n)s).") % {"n": len(rows)})
    with transaction.atomic():
        CenterRecipient.objects.bulk_create([
            CenterRecipient(campaign=campaign, contact=r["contact"], user=r["user"], email=r["email"], name=r["name"][:150],
                            language=r["language"]) for r in rows])
        campaign.audience_size = len(rows)
        record_strict(request=request, actor=user, action="email_center.campaign_launch", target=f"email-campaign:{campaign.pk}",
                      result="allowed", after={"audience": len(rows), "needs_approval": len(rows) > approval_threshold()})
        if len(rows) > approval_threshold():
            req = approvals.create_request(
                user=user, action=APPROVAL_ACTION, payload={"campaign_id": campaign.pk},
                summary=f"Send email campaign '{campaign.name}' to {len(rows)} people", request=request)
            campaign.approval, campaign.status = req, CenterCampaign.PENDING
            campaign.save(update_fields=["audience_size", "approval", "status"])
        else:
            campaign.save(update_fields=["audience_size"])
            _go(campaign)
    return campaign


def _execute_approved(req) -> dict:
    c = CenterCampaign.objects.select_for_update().get(pk=req.payload["campaign_id"])
    if c.status != CenterCampaign.PENDING:
        return {"campaign": c.pk, "status": c.status}
    _go(c)
    return {"campaign": c.pk, "status": c.status}


def _register_approval():
    from apps.core import approvals

    approvals.register(approvals.ApprovalAction(
        key=APPROVAL_ACTION, request_permission="notifications.manage", approve_permission="notifications.manage",
        execute=_execute_approved, risk="high"))


_register_approval()


def set_state(campaign: CenterCampaign, user, action: str, request=None) -> None:
    from apps.core.audit import record_strict

    moves = {"pause": ({CenterCampaign.SENDING, CenterCampaign.SCHEDULED}, CenterCampaign.PAUSED),
             "resume": ({CenterCampaign.PAUSED}, CenterCampaign.SENDING),
             "cancel": ({CenterCampaign.DRAFT, CenterCampaign.PENDING, CenterCampaign.SCHEDULED, CenterCampaign.SENDING,
                         CenterCampaign.PAUSED}, CenterCampaign.CANCELLED)}
    if action not in moves:
        raise CenterError(_("Unknown action."))
    allowed, new = moves[action]
    if campaign.status not in allowed:
        raise CenterError(_("This campaign cannot be changed from its current state."))
    with transaction.atomic():
        old = campaign.status
        campaign.status = new
        if action == "resume" and campaign.started_at is None:
            campaign.started_at = timezone.now()
        campaign.save(update_fields=["status", "started_at"])
        if action == "cancel":
            campaign.recipients.filter(status=CenterRecipient.PENDING).update(status=CenterRecipient.SKIPPED, reason="cancelled")
        record_strict(request=request, actor=user, action=f"email_center.campaign_{action}", target=f"email-campaign:{campaign.pk}",
                      result="allowed", before={"status": old}, after={"status": new})


def send_batch(campaign: CenterCampaign) -> int:
    """One minute of sending: at most `per_minute` pending recipients, never past a provider's daily cap."""
    footer = legal_footer()
    if footer is None:
        return 0
    sent = 0
    ids = list(campaign.recipients.filter(status=CenterRecipient.PENDING).values_list("pk", flat=True)[:campaign.per_minute])
    for rid in ids:
        campaign.refresh_from_db(fields=["status"])
        if campaign.status != CenterCampaign.SENDING:
            break
        rec = CenterRecipient.objects.select_related("contact", "user").get(pk=rid)
        out = deliver(rec, campaign.template, language_mode=campaign.language, footer=footer)
        if out == "wait":
            break
        sent += out == "sent"
    if campaign.status == CenterCampaign.SENDING and not campaign.recipients.filter(status=CenterRecipient.PENDING).exists():
        campaign.status, campaign.finished_at = CenterCampaign.DONE, timezone.now()
        campaign.save(update_fields=["status", "finished_at"])
    return sent


def dispatch_due(now=None) -> dict:
    """The Celery task body: start scheduled campaigns that are due, then send one batch of each running one."""
    now = now or timezone.now()
    for c in CenterCampaign.objects.filter(status=CenterCampaign.SCHEDULED, scheduled_at__lte=now):
        c.status, c.started_at = CenterCampaign.SENDING, now
        c.save(update_fields=["status", "started_at"])
    total = 0
    for c in CenterCampaign.objects.filter(status=CenterCampaign.SENDING).select_related("template"):
        total += send_batch(c)
    expired = CenterInvitation.objects.filter(status=CenterInvitation.PENDING, expires_at__lte=now).update(
        status=CenterInvitation.EXPIRED)
    return {"sent": total, "invitations_expired": expired}


def stats(campaign: CenterCampaign) -> dict:
    qs = campaign.recipients
    n = lambda **kw: qs.filter(**kw).count()  # noqa: E731
    sent = n(status=CenterRecipient.SENT)
    row = {"audience": campaign.audience_size, "sent": sent, "pending": n(status=CenterRecipient.PENDING),
           "failed": n(status=CenterRecipient.FAILED), "skipped": n(status=CenterRecipient.SKIPPED),
           "delivered": n(delivered_at__isnull=False), "opened": n(opened_at__isnull=False),
           "clicked": n(clicked_at__isnull=False), "bounced": n(bounced_at__isnull=False),
           "complained": n(complained_at__isnull=False), "unsubscribed": n(unsubscribed_at__isnull=False)}
    for k in ("delivered", "opened", "clicked", "bounced", "complained", "unsubscribed"):
        row[f"{k}_rate"] = round(100 * row[k] / sent, 1) if sent else None
    return row


# ── tracking and unsubscribe ───────────────────────────────────────────────────────────────────────
def mark(rec: CenterRecipient, field: str) -> bool:
    """Set a tracking time once. True when it was new."""
    if getattr(rec, field) is not None:
        return False
    setattr(rec, field, timezone.now())
    rec.save(update_fields=[field])
    return True


def apply_unsubscribe(rec: CenterRecipient) -> None:
    mark(rec, "unsubscribed_at")
    if rec.user_id:
        from apps.legal.models import MarketingPreference

        pref, _c = MarketingPreference.objects.get_or_create(user=rec.user)
        pref.email_marketing_opt_in, pref.unsubscribed_at = False, timezone.now()
        pref.save(update_fields=["email_marketing_opt_in", "unsubscribed_at"])
    contact = rec.contact or EmailContact.objects.filter(email=rec.email.lower()).first()
    if contact is not None:
        contact.status, contact.unsubscribed_at = EmailContact.UNSUBSCRIBED, timezone.now()
        contact.save(update_fields=["status", "unsubscribed_at"])
    if not rec.user_id:
        suppress(rec.email, "unsubscribe", "one-click unsubscribe")


def recipient_from_unsub_token(token: str) -> CenterRecipient | None:
    try:
        tid = signing.TimestampSigner(salt=UNSUB_SALT).unsign(token, max_age=UNSUB_MAX_AGE)
    except signing.BadSignature:
        return None
    return CenterRecipient.objects.select_related("user", "contact").filter(tracking_id=tid).first()


# ── invitations ───────────────────────────────────────────────────────────────────────────────────────
def _invite_template() -> CenterTemplate:
    t = CenterTemplate.objects.filter(kind=CenterTemplate.INVITATION, status=CenterTemplate.APPROVED).order_by("pk").first()
    if t is None:
        raise CenterError(_("There is no approved invitation template."))
    return t


def invite_token(inv: CenterInvitation) -> str:
    return signing.dumps({"i": inv.pk, "t": inv.token}, salt=INVITE_SALT)


def _send_invitation(inv: CenterInvitation) -> str:
    footer = legal_footer()
    if footer is None:
        raise CenterError(_("Fill in the company name and address under Legal entity before sending email."))
    if not providers():
        raise CenterError(_("No sending provider is set up."))
    rec = inv.recipient
    if rec is None or rec.status != CenterRecipient.PENDING:
        rec = CenterRecipient.objects.create(email=inv.email, name=inv.name, language=inv.language)
        inv.recipient = rec
    link = signup_url(inv.email, invite_token(inv))
    out = deliver(rec, _invite_template(), language_mode=inv.language, footer=footer, invite_link=link, marketing=False)
    if out == "sent":
        inv.sent_at = timezone.now()
    inv.save(update_fields=["recipient", "sent_at"])
    return out


def create_invitation(user, *, email, role="candidate", plan_slug="", language="en", name="", request=None) -> CenterInvitation:
    from django.contrib.auth import get_user_model

    from apps.core.audit import record_strict

    addr = check_address(email)
    if role not in dict(CenterInvitation.ROLES):
        raise CenterError(_("Invitations can only give the candidate or company role."))
    if get_user_model().all_objects.filter(email__iexact=addr).exists():
        raise CenterError(_("This person already has an account."))
    if CenterInvitation.objects.filter(email=addr, status=CenterInvitation.PENDING, expires_at__gt=timezone.now()).exists():
        raise CenterError(_("A pending invitation exists for this address. Resend it instead."))
    if is_suppressed(addr):
        raise CenterError(_("This address is on the suppression list."))
    plan_slug = (plan_slug or "").strip()
    if plan_slug:
        from apps.payments.models import Plan

        if not Plan.objects.filter(slug=plan_slug).exists():
            raise CenterError(_("The plan does not exist."))
    with transaction.atomic():
        inv = CenterInvitation.objects.create(
            email=addr, name=str(name or "").strip()[:150], language=_lang(language), role=role, plan_slug=plan_slug,
            token=secrets.token_urlsafe(32), expires_at=timezone.now() + timedelta(days=INVITE_DAYS), invited_by=user)
        record_strict(request=request, actor=user, action="email_center.invite_create", target=f"email-invitation:{inv.pk}",
                      result="allowed", after={"role": role, "plan": plan_slug})
    _send_invitation(inv)
    return inv


def resend_invitation(inv: CenterInvitation, user, request=None) -> str:
    from apps.core.audit import record_strict

    if inv.status in (CenterInvitation.ACCEPTED, CenterInvitation.REVOKED):
        raise CenterError(_("This invitation cannot be sent again."))
    with transaction.atomic():
        inv.status = CenterInvitation.PENDING
        inv.token = secrets.token_urlsafe(32)
        inv.expires_at = timezone.now() + timedelta(days=INVITE_DAYS)
        inv.resend_count += 1
        inv.recipient = None
        inv.save(update_fields=["status", "token", "expires_at", "resend_count", "recipient"])
        record_strict(request=request, actor=user, action="email_center.invite_resend", target=f"email-invitation:{inv.pk}",
                      result="allowed", after={"resend_count": inv.resend_count})
    return _send_invitation(inv)


def revoke_invitation(inv: CenterInvitation, user, request=None) -> None:
    from apps.core.audit import record_strict

    if inv.status != CenterInvitation.PENDING:
        raise CenterError(_("Only a pending invitation can be revoked."))
    with transaction.atomic():
        inv.status, inv.revoked_at = CenterInvitation.REVOKED, timezone.now()
        inv.save(update_fields=["status", "revoked_at"])
        record_strict(request=request, actor=user, action="email_center.invite_revoke", target=f"email-invitation:{inv.pk}",
                      result="allowed")


def accept_for_user(user, signed: str | None = None) -> CenterInvitation | None:
    """Called by the normal sign-up. Matches the signed link, else the address. Never raises into the sign-up."""
    from apps.core.audit import record

    inv = None
    if signed:
        try:
            data = signing.loads(signed, salt=INVITE_SALT, max_age=INVITE_DAYS * 86400 + 3600)
            inv = CenterInvitation.objects.filter(pk=data["i"], token=data["t"]).first()
        except (signing.BadSignature, KeyError, TypeError):
            inv = None
    if inv is None:
        inv = CenterInvitation.objects.filter(email__iexact=user.email, status=CenterInvitation.PENDING).order_by("-pk").first()
    if inv is None or inv.status != CenterInvitation.PENDING or inv.expires_at <= timezone.now():
        return None
    if inv.email.lower() != (user.email or "").lower():
        return None
    inv.status, inv.accepted_at, inv.accepted_user = CenterInvitation.ACCEPTED, timezone.now(), user
    inv.save(update_fields=["status", "accepted_at", "accepted_user"])
    if user.role in ("jobseeker", "user", "employer"):
        want = "employer" if inv.role == "company" else "jobseeker"
        if user.role != want:
            user.role = want
            user.save(update_fields=["role"])
    note = ""
    if inv.plan_slug:
        try:
            from apps.payments.admin_pricing import create_grant

            create_grant({"target_type": "user", "target_id": str(user.pk), "kind": "plan", "plan": inv.plan_slug,
                          "reason": f"Invitation #{inv.pk}"}, granted_by=inv.invited_by)
            note = f"plan {inv.plan_slug} granted"
        except Exception:
            logger.exception("invitation plan grant failed")
            note = "plan grant failed"
    record(actor=user, action="email_center.invite_accept", target=f"email-invitation:{inv.pk}", result="allowed",
           reason=note, after={"role": inv.role, "plan": inv.plan_slug})
    return inv


# ── AI writer ─────────────────────────────────────────────────────────────────────────────────────
AI_SYSTEM = (
    "You write short, friendly, honest marketing and onboarding emails for a job platform in Egypt. Reply with one JSON "
    "object with the keys subject_en, body_en, subject_ar, body_ar. Plain text bodies, paragraphs separated by a blank "
    "line. The only placeholders you may use are {name}, {first_name}, {signup_link}, {unsubscribe_link}. Do not invent "
    "discounts, prices, deadlines or facts. Do not write a footer or an unsubscribe line: the system adds them. Leave a "
    "language out (empty strings) when it was not requested.")


def ai_draft(user, brief: str, language: str, kind: str, request=None) -> CenterTemplate:
    """Brief + language -> a DRAFT template (labelled AI draft). Nothing is sent; a person approves it first."""
    from apps.core.audit import record_strict
    from apps.intelligence import gateway
    from apps.intelligence.llm_plugin import LLMRequest

    brief = (brief or "").strip()
    if not 10 <= len(brief) <= 500:
        raise CenterError(_("Write a brief of 10 to 500 characters."))
    if language not in ("en", "ar", "both"):
        raise CenterError(_("Choose a language."))
    if kind not in dict(CenterTemplate.KINDS):
        raise CenterError(_("Choose a template type."))
    req = LLMRequest(prompt=f"Email type: {kind}. Languages: {language}. Brief: {brief}", system_prompt=AI_SYSTEM,
                     json_mode=True, max_tokens=1200, temperature=0.5, operation="email_center_draft",
                     user_id=getattr(user, "pk", None))
    try:
        resp = gateway.generate(req, feature="email_center_draft")
    except gateway.AIGatewayError:
        raise CenterError(_("The AI service is not available now. Try again later."))
    try:
        raw = resp.content.strip()
        raw = raw[raw.index("{"): raw.rindex("}") + 1]
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError
    except ValueError:
        raise CenterError(_("The AI answer could not be read. Try again."))
    want = {"en": ("en",), "ar": ("ar",), "both": ("en", "ar")}[language]
    fields = {"name": f"AI draft {timezone.now():%Y-%m-%d %H:%M:%S} {brief[:40]}"}
    for lang in ("en", "ar"):
        for part in ("subject", "body"):
            fields[f"{part}_{lang}"] = str(data.get(f"{part}_{lang}") or "").strip() if lang in want else ""
    try:
        fields = clean_template_fields(fields)
    except CenterError:
        raise CenterError(_("The AI draft used a variable that is not allowed, or was empty. Try again."))
    with transaction.atomic():
        t = CenterTemplate.objects.create(kind=kind, status=CenterTemplate.DRAFT, is_ai_draft=True,
                                          ai_model=(resp.model or "")[:120], ai_brief=brief[:500], created_by=user, **fields)
        record_strict(request=request, actor=user, action="email_center.ai_draft", target=f"email-template:{t.pk}",
                      result="allowed", after={"language": language, "kind": kind})
    return t

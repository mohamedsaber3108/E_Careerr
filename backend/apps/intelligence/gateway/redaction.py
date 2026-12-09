"""
Per-provider redaction policy (master spec 11.1): which kinds of personal data are stripped from the text before it
is sent to one provider. Staff edit the policy on the "AI Model & API Key" page (ai.config, step-up, reason, audit);
the gateway applies it to every text call (`generate`) and every agent turn (`http_agent_model`).

A provider with no policy row gets no extra stripping, which is what the platform did before the policy existed.
Text is cut in memory only: the policy never stores or logs the text it cut.
"""
from __future__ import annotations

import dataclasses
import re

from apps.intelligence import pii

from .errors import AIPIIBlocked
from .sanitize import _PATTERNS as _SECRET_PATTERNS

# class key -> label shown on the page
CLASSES = {
    "email": "Email addresses",
    "phone": "Phone numbers",
    "id_number": "Long ID numbers (for example the national ID)",
    "card_number": "Payment card numbers",
    "secret": "API keys and tokens",
}

_CARD = re.compile(r"(?<![\w])(?:\d[ -]?){13,19}(?![\w])")


def _luhn(digits: str) -> bool:
    total, flip = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if flip:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
        flip = not flip
    return total % 10 == 0


def _card(match: re.Match) -> str:
    digits = re.sub(r"\D", "", match.group(0))
    return "[card]" if 13 <= len(digits) <= 19 and _luhn(digits) else match.group(0)


def redact(text: str, classes) -> str:
    """Strip the chosen classes. Unknown class names are ignored."""
    if not text or not classes:
        return text
    chosen = set(classes) & set(CLASSES)
    out = text
    if "secret" in chosen:
        for p in _SECRET_PATTERNS:
            out = p.sub("[key]", out)
    if chosen & {"phone", "id_number", "card_number"}:
        out = out.translate(pii._ARABIC_DIGITS)
    if "email" in chosen:
        out = pii._EMAIL.sub("[email]", out)
    if "card_number" in chosen:
        out = _CARD.sub(_card, out)
    if "id_number" in chosen:
        out = pii._LONG_ID.sub("[id-number]", out)
    if "phone" in chosen:
        out = pii._PHONE.sub(lambda m: "[phone]" if pii._is_phone(m.group(0)) else m.group(0), out)
    return out


def policy_for(provider: str) -> list[str]:
    from apps.intelligence.models import AIRedactionPolicy

    row = AIRedactionPolicy.objects.filter(provider=provider).values_list("classes", flat=True).first()
    return [c for c in (row or []) if c in CLASSES]


def no_pii_text(text: str) -> str:
    """SEC-24: the existing PII redaction (pii.redact_pii), then a check that no email or phone is left.

    Raises AIPIIBlocked when one is left. The refusal never carries the text.
    """
    if not text:
        return text
    out = pii.redact_pii(text, names_addresses=True)
    if pii._EMAIL.search(out):
        raise AIPIIBlocked("email address")
    if any(pii._is_phone(m.group(0)) for m in pii._PHONE.finditer(out)):
        raise AIPIIBlocked("phone number")
    return out


def _no_pii_on() -> bool:
    from .resolve import no_pii

    return no_pii()


def apply_texts(texts: list[str], provider: str) -> list[str]:
    """Texts for an embedding call: no-PII mode first (when on), then the provider's policy."""
    if _no_pii_on():
        texts = [no_pii_text(t) for t in texts]
    classes = policy_for(provider)
    return [redact(t, classes) for t in texts] if classes else texts


def apply_request(request, provider: str):
    """A copy of the LLMRequest with the provider's classes stripped from prompt and system prompt."""
    if _no_pii_on():
        request = dataclasses.replace(request, prompt=no_pii_text(request.prompt),
                                      system_prompt=no_pii_text(request.system_prompt))
    classes = policy_for(provider)
    if not classes:
        return request
    return dataclasses.replace(request, prompt=redact(request.prompt, classes),
                               system_prompt=redact(request.system_prompt, classes))


def apply_turns(system: str, turns: list[dict], provider: str) -> tuple[str, list[dict]]:
    """The same for an agent turn list (see http_agent_model._neutral). Tool call arguments are cut too."""
    if _no_pii_on():
        system, turns = _no_pii_turns(system, turns)
    classes = policy_for(provider)
    if not classes:
        return system, turns
    cut = []
    for t in turns:
        cut.append({**t, "text": [redact(x, classes) for x in t.get("text", [])],
                    "results": [{**r, "content": redact(str(r.get("content", "")), classes)} for r in t.get("results", [])],
                    "calls": [{**c, "args": _cut_args(c.get("args"), classes)} for c in t.get("calls", [])]})
    return redact(system, classes), cut


def _no_pii_turns(system: str, turns: list[dict]) -> tuple[str, list[dict]]:
    cut = []
    for t in turns:
        cut.append({**t, "text": [no_pii_text(x) for x in t.get("text", [])],
                    "results": [{**r, "content": no_pii_text(str(r.get("content", "")))} for r in t.get("results", [])],
                    "calls": [{**c, "args": _no_pii_args(c.get("args"))} for c in t.get("calls", [])]})
    return no_pii_text(system), cut


def _no_pii_args(value):
    if isinstance(value, str):
        return no_pii_text(value)
    if isinstance(value, dict):
        return {k: _no_pii_args(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_no_pii_args(v) for v in value]
    return value


def _cut_args(value, classes):
    if isinstance(value, str):
        return redact(value, classes)
    if isinstance(value, dict):
        return {k: _cut_args(v, classes) for k, v in value.items()}
    if isinstance(value, list):
        return [_cut_args(v, classes) for v in value]
    return value

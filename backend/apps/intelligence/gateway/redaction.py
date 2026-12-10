"""
Per-provider redaction policy (master spec 11.1): which kinds of personal data are stripped from the text before it
is sent to one provider. Staff edit the policy on the "AI Model & API Key" page (ai.config, step-up, reason, audit);
the gateway applies it to every text call (`generate`) and every agent turn (`http_agent_model`).

A provider with no policy row gets no extra stripping, which is what the platform did before the policy existed.
Text is cut in memory only: the policy never stores or logs the text it cut.
"""
from __future__ import annotations

import dataclasses
import logging
import re

from apps.intelligence import pii

from .errors import AIPIIBlocked
from .sanitize import _PATTERNS as _SECRET_PATTERNS

logger = logging.getLogger(__name__)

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


def known_names_for(user_id) -> list[str]:
    """The names this user gave the platform (AI-11): account first/last/full name, the CV's parsed name and the
    names on their resumes. Empty for a call with no user (system jobs, staff runs, anonymous calls).
    A failed lookup returns what was found so far: the cue rules still run, so nothing blocks the call.
    """
    if not user_id:
        return []
    from .agent_usage import current

    actor = current()
    memo = actor.names_memo if actor.user_id == user_id else None  # inside an agent run for this user
    if memo is not None and user_id in memo:
        return list(memo[user_id])
    names, ok = _lookup_names(user_id)
    if memo is not None and ok:
        memo[user_id] = names
    return list(names)


def _lookup_names(user_id) -> tuple[list[str], bool]:
    names: list[str] = []
    try:
        from django.contrib.auth import get_user_model

        user = get_user_model().objects.filter(pk=user_id).first()
        if user is None:
            return [], False
        names += [user.first_name, user.last_name, user.full_name]
        profile = getattr(user, "career_profile", None)
        data = getattr(profile, "cv_parsed_data", None)
        if isinstance(data, dict):
            names += [data.get("full_name"), data.get("name")]
        for info in user.resumes.values_list("personal_info", flat=True)[:5]:
            if isinstance(info, dict):
                names += [info.get("full_name"), info.get("name")]
    except Exception:
        logger.warning("known_names_for: lookup failed", exc_info=True)
        return [n.strip() for n in names if isinstance(n, str) and n.strip()], False
    return [n.strip() for n in names if isinstance(n, str) and n.strip()], True


def own_name_for_reply(user_id, texts, system_texts=()) -> str:
    """The name to put back for [NAME] in this user's reply, or "" (keep the markers).

    Restored only when no-PII mode is on, the user is known, the request held one of the user's own names, and the
    cue rules masked no other person's name (so every [NAME] the model saw was this user). The reply goes back to
    that same user only. [ADDRESS] is never restored. A model that invents its own "[NAME]" placeholder in a
    template gets the user's name there too: known limit.
    """
    if not _no_pii_on():
        return ""
    names = known_names_for(user_id)
    if not names:
        return ""
    from apps.intelligence import pii_names

    own = others = 0
    for t in texts:  # user side: cue rules ran on it, so another person's name there stops the restore
        if not t:
            continue
        masked = pii_names.redact_names(t, names, cues=False)
        own += masked.count("[NAME]") - t.count("[NAME]")
        others += pii_names.cue_name_count(masked)
    for t in system_texts:  # system prompts mask only the user's own names (name_cues=False): no cue count
        if t:
            own += pii_names.redact_names(t, names, cues=False).count("[NAME]") - t.count("[NAME]")
    if not own or others:
        return ""
    user = next((n for n in names if " " in n), names[0])
    return user


def restore_own_name(user_id, texts, reply: str, system_texts=()) -> str:
    name = own_name_for_reply(user_id, texts, system_texts) if reply and "[NAME]" in reply else ""
    return reply.replace("[NAME]", name) if name else reply


def no_pii_text(text: str, known_names=(), name_cues: bool = True) -> str:
    """SEC-24: the existing PII redaction (pii.redact_pii), then a check that no email or phone is left.

    Raises AIPIIBlocked when one is left. The refusal never carries the text.
    known_names: the calling user's own names. name_cues=False (system prompts) masks only those names: the cue rules
    would read the assistant's own "اسمي راشد" as a person.
    """
    if not text:
        return text
    out = pii.redact_pii(text, names_addresses=True, known_names=known_names, name_cues=name_cues)
    if pii._EMAIL.search(out):
        raise AIPIIBlocked("email address")
    if any(pii._is_phone(m.group(0)) for m in pii._PHONE.finditer(out)):
        raise AIPIIBlocked("phone number")
    return out


def _no_pii_on() -> bool:
    from .resolve import no_pii

    return no_pii()


def apply_texts(texts: list[str], provider: str, user_id=None) -> list[str]:
    """Texts for an embedding call: no-PII mode first (when on), then the provider's policy."""
    if _no_pii_on():
        names = known_names_for(user_id)
        texts = [no_pii_text(t, names) for t in texts]
    classes = policy_for(provider)
    return [redact(t, classes) for t in texts] if classes else texts


def apply_request(request, provider: str):
    """A copy of the LLMRequest with the provider's classes stripped from prompt and system prompt."""
    if _no_pii_on():
        names = known_names_for(request.user_id)
        request = dataclasses.replace(request, prompt=no_pii_text(request.prompt, names),
                                      system_prompt=no_pii_text(request.system_prompt, names, name_cues=False))
    classes = policy_for(provider)
    if not classes:
        return request
    return dataclasses.replace(request, prompt=redact(request.prompt, classes),
                               system_prompt=redact(request.system_prompt, classes))


def _agent_user_id():
    from .agent_usage import current

    return current().user_id


def apply_turns(system: str, turns: list[dict], provider: str, user_id=None) -> tuple[str, list[dict]]:
    """The same for an agent turn list (see http_agent_model._neutral). Tool call arguments are cut too.

    user_id defaults to the user the agent run acts for (agent_usage.acting_for); staff and system runs have none.
    """
    user_id = user_id or _agent_user_id()
    if _no_pii_on():
        system, turns = _no_pii_turns(system, turns, user_id)
    classes = policy_for(provider)
    if not classes:
        return system, turns
    cut = []
    for t in turns:
        cut.append({**t, "text": [redact(x, classes) for x in t.get("text", [])],
                    "results": [{**r, "content": redact(str(r.get("content", "")), classes)} for r in t.get("results", [])],
                    "calls": [{**c, "args": _cut_args(c.get("args"), classes)} for c in t.get("calls", [])]})
    return redact(system, classes), cut


def _no_pii_turns(system: str, turns: list[dict], user_id=None) -> tuple[str, list[dict]]:
    names = known_names_for(user_id)
    cut = []
    for t in turns:
        cut.append({**t, "text": [no_pii_text(x, names) for x in t.get("text", [])],
                    "results": [{**r, "content": no_pii_text(str(r.get("content", "")), names)}
                                for r in t.get("results", [])],
                    "calls": [{**c, "args": _no_pii_args(c.get("args"), names)} for c in t.get("calls", [])]})
    return no_pii_text(system, names, name_cues=False), cut


def turn_texts(turns: list[dict]) -> list[str]:
    """The user-side texts of an agent turn list (not the system prompt), for own_name_for_reply."""
    out: list[str] = []
    for t in turns:
        out += list(t.get("text", [])) + [str(r.get("content", "")) for r in t.get("results", [])]
    return out


def _no_pii_args(value, names=()):
    if isinstance(value, str):
        return no_pii_text(value, names)
    if isinstance(value, dict):
        return {k: _no_pii_args(v, names) for k, v in value.items()}
    if isinstance(value, list):
        return [_no_pii_args(v, names) for v in value]
    return value


def _cut_args(value, classes):
    if isinstance(value, str):
        return redact(value, classes)
    if isinstance(value, dict):
        return {k: _cut_args(v, classes) for k, v in value.items()}
    if isinstance(value, list):
        return [_cut_args(v, classes) for v in value]
    return value

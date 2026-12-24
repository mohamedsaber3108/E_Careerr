"""Which skills a job asks for: one place to write them and one to read them.

JobSkill rows are written by extraction, Tag rows by import and by employers. Matching must read both; reading
only tags left every collected job with "no required skills listed".
"""
from __future__ import annotations

import html
import re
from urllib.parse import quote

from .lexicon import canonical, find

_TAG = re.compile(r"<[^>]+>")


def plain(text: str) -> str:
    """Job text without markup. Some sources encode twice, so decode until nothing changes (3 times at most)."""
    for _ in range(3):
        decoded = html.unescape(text or "")
        if decoded == text:
            break
        text = decoded
    return _TAG.sub("\n", text or "")


def names(job) -> set[str]:
    """Lower-case canonical names. Prefetch "tags" and "skills__skill" before calling this in a loop."""
    out = {canonical(t.name).lower() for t in job.tags.all() if getattr(t, "name", None)} if hasattr(job, "tags") else set()
    if hasattr(job, "skills") and hasattr(job.skills, "all"):
        out |= {canonical(row.skill.name).lower() for row in job.skills.all()}
    return out


def store(job, dry_run: bool = False) -> list[str]:
    """Find the skills in the job's own title and text and store the new ones. Safe to run again."""
    from .models import JobSkill, Skill

    found = [f["skill"] for f in find(plain(job.description), job.title, job.company.name if job.company_id else "")]
    if dry_run or not found:
        return found
    have = {canonical(n).lower() for n in JobSkill.objects.filter(job=job).values_list("skill__name", flat=True)}
    for name in found:
        if name.lower() in have:
            continue
        skill = Skill.objects.filter(name__iexact=name).order_by("pk").first() or Skill.objects.create(
            name=name, esco_uri=f"urn:usam:skill:{quote(name.lower(), safe='')}")  # esco_uri is unique, so never blank
        JobSkill.objects.get_or_create(job=job, skill=skill, defaults={"source": "import"})
    return found

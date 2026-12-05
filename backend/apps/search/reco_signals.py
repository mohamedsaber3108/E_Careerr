"""Behaviour signals and plain explanations for recommendations [08-tracking 3].

Used by apps.search.recommendation_engine (the engine behind
GET /api/v1/career/recommendations/). Deterministic, no AI.

Preference weights come from the user's last 90 days of saved (+), applied (++),
viewed (small +) and dismissed (-) jobs, spread over the job attributes the engine
already scores: skills, industry, location, remote/work arrangement, seniority.
The weights become a bounded multiplier on the existing score (at most +/-10%).
The boost is gated by settings.RECO_BEHAVIOUR_SIGNALS_ENABLED (default False).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Any, Dict, Iterable, List, Optional, Set

from django.conf import settings
from django.utils import timezone

WINDOW_DAYS = 90
MAX_BOOST = 0.10
MAX_REASONS = 3
REMOTE_ARRANGEMENTS = ("remote", "hybrid")
VIEW_W, SAVE_W, APPLY_W, DISMISS_W = 0.3, 1.0, 1.5, -1.0


def signals_enabled() -> bool:
    return bool(getattr(settings, "RECO_BEHAVIOUR_SIGNALS_ENABLED", False))


def _attrs(job, skill_ids: Iterable[int]) -> List[tuple]:
    """Attribute keys of a job over the dimensions the engine scores."""
    keys = [("skill", sid) for sid in skill_ids]
    if job.industry:
        keys.append(("industry", job.industry))
    if job.location:
        keys.append(("location", job.location.strip().lower()))
    if job.experience_level:
        keys.append(("level", job.experience_level))
    keys.append(("remote", job.work_arrangement in REMOTE_ARRANGEMENTS))
    return keys


def _job_skill_ids(job) -> List[int]:
    # job.skills are JobSkill rows; prefetched by callers.
    return [s.skill_id for s in job.skills.all()]


class BehaviourProfile:
    """Per-user signals. Loaded with a handful of aggregate queries per request."""

    def __init__(self, applied_ids: Set[int], weights: Dict[tuple, float],
                 interacted: Dict[str, Set[int]]):
        self.applied_ids = applied_ids
        self.weights = weights  # attribute key -> value in [-1, 1]
        self.interacted = interacted  # "saved" / "viewed" -> job ids

    @classmethod
    def load(cls, user) -> "BehaviourProfile":
        from apps.employers.models import JobApplication

        applied = set(JobApplication.objects.filter(user=user).values_list("job_id", flat=True))
        if not signals_enabled():
            return cls(applied, {}, {})

        from apps.jobs.models import Job
        from apps.skills.models import JobSkill
        from apps.users.models import RecommendationFeedback, SavedJob

        since = timezone.now() - timedelta(days=WINDOW_DAYS)
        job_w: Dict[int, float] = defaultdict(float)
        interacted: Dict[str, Set[int]] = {"saved": set(), "viewed": set()}

        for jid in SavedJob.objects.filter(user=user, saved_at__gte=since).values_list("job_id", flat=True):
            job_w[jid] += SAVE_W
            interacted["saved"].add(jid)
        for jid in JobApplication.objects.filter(user=user, applied_at__gte=since).values_list("job_id", flat=True):
            job_w[jid] += APPLY_W
        for jid, signal in RecommendationFeedback.objects.filter(
            user=user, updated_at__gte=since, signal__in=["view", "dismiss", "not_interested"]
        ).values_list("job_id", "signal"):
            if signal == "view":
                job_w[jid] += VIEW_W
                interacted["viewed"].add(jid)
            else:
                job_w[jid] += DISMISS_W

        if not job_w:
            return cls(applied, {}, interacted)

        skills_by_job: Dict[int, List[int]] = defaultdict(list)
        for jid, sid in JobSkill.objects.filter(job_id__in=job_w).values_list("job_id", "skill_id"):
            skills_by_job[jid].append(sid)

        totals: Dict[tuple, float] = defaultdict(float)
        norm = sum(abs(w) for w in job_w.values()) or 1.0
        for job in Job.objects.filter(id__in=job_w):
            for key in _attrs(job, skills_by_job.get(job.id, [])):
                totals[key] += job_w[job.id]
        weights = {k: max(-1.0, min(1.0, v / norm)) for k, v in totals.items()}
        return cls(applied, weights, interacted)

    def multiplier(self, job) -> float:
        """1 + bounded boost; exactly 1.0 when there is nothing to apply."""
        if not self.weights:
            return 1.0
        keys = _attrs(job, _job_skill_ids(job))
        vals = [self.weights.get(k, 0.0) for k in keys]
        mean = sum(vals) / len(vals) if vals else 0.0
        return 1.0 + MAX_BOOST * max(-1.0, min(1.0, mean))

    def liked(self, key: tuple) -> bool:
        return self.weights.get(key, 0.0) > 0.15


def build_why(job, factors: Optional[Dict[str, Any]], profile: Optional[BehaviourProfile],
              open_to_remote: bool = False) -> List[Dict[str, str]]:
    """Up to 3 reasons: [{'code': ..., 'text': ...}]. Existing score parts first."""
    why: List[Dict[str, str]] = []
    factors = factors or {}
    matched = (factors.get("skills") or {}).get("matched", 0)
    if matched:
        why.append({"code": "skills_match", "text": f"Matches {matched} of your skills"})
    exp = factors.get("experience")
    if exp and abs(exp["expected"] - exp["user_years"]) <= 2:
        why.append({"code": "experience_fit", "text": "Fits your years of experience"})
    is_remote = job.work_arrangement in REMOTE_ARRANGEMENTS
    if profile and profile.weights:
        if any(profile.liked(("skill", s)) for s in _job_skill_ids(job)):
            why.append({"code": "similar_to_saved", "text": "Similar to jobs you saved or viewed"})
        if is_remote and profile.liked(("remote", True)):
            why.append({"code": "remote_preferred", "text": "Remote or hybrid, like you prefer"})
        elif job.industry and profile.liked(("industry", job.industry)):
            why.append({"code": "similar_to_saved", "text": "Same industry as jobs you saved or viewed"})
    if is_remote and open_to_remote and not any(w["code"] == "remote_preferred" for w in why):
        why.append({"code": "remote_ok", "text": "Remote or hybrid, which suits your preference"})
    if not why:
        why.append({"code": "profile_fit", "text": "General fit with your profile"})
    seen, out = set(), []
    for w in why:
        if (w["code"], w["text"]) not in seen:
            seen.add((w["code"], w["text"]))
            w["text_ar"] = _arabic_reason(w["text"], matched)
            out.append(w)
    return out[:MAX_REASONS]


_AR_REASONS = {
    "Fits your years of experience": "تناسب سنوات خبرتك",
    "Similar to jobs you saved or viewed": "تشبه وظائف حفظتها أو شاهدتها",
    "Remote or hybrid, like you prefer": "عن بُعد أو هجينة، كما تفضّل",
    "Same industry as jobs you saved or viewed": "نفس مجال وظائف حفظتها أو شاهدتها",
    "Remote or hybrid, which suits your preference": "عن بُعد أو هجينة، وهذا يناسب تفضيلك",
    "General fit with your profile": "مناسبة لملفك بشكل عام",
}


def _arabic_reason(text: str, matched: int) -> str:
    """Arabic text for a reason (spec rule: every user-facing string in AR and EN)."""
    if text.startswith("Matches "):
        return f"تطابق {matched} من مهاراتك"
    return _AR_REASONS.get(text, text)


def finalize_model_path(user, items: List[Dict[str, Any]], engine) -> List[Dict[str, Any]]:
    """Visibility filter, applied exclusion, boost and `why` for the ML-model path.

    One query loads the visible candidates (with skills); items that are not
    visible, or were already applied to, are dropped.
    """
    from apps.jobs.models import Job

    profile = BehaviourProfile.load(user)
    uuids = [i["job_id"] for i in items]
    jobs = {
        str(j.uuid): j
        for j in Job.objects.visible().filter(uuid__in=uuids).prefetch_related("skills")
    }
    out = []
    for item in items:
        job = jobs.get(item["job_id"])
        if job is None or job.id in profile.applied_ids:
            continue
        mult = profile.multiplier(job)
        if mult != 1.0:
            item["score"] = round(item["score"] * mult, 3)
        profile_obj = getattr(user, "career_profile", None)
        item["why"] = build_why(
            job, item.get("match_factors"), profile,
            bool(getattr(profile_obj, "open_to_remote", False)),
        )
        out.append(item)
    out.sort(key=lambda x: x["score"], reverse=True)
    return out

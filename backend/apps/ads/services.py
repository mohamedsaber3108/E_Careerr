"""Choosing and counting ads (FT-17). See models.py for the owner's rules.

An ad is served only when ALL of these hold; any one failing answers "no ads" and nothing else:
  1. the master switch `ads` is on for this user (default OFF, also with no row);
  2. the surface is one of SURFACES and not forbidden;
  3. the placement for the surface exists and is enabled;
  4. the user's plan is not ad-free (catalogue feature `ad_free`; a paid plan with it never sees ads);
  5. the creative is active, approved, inside its dates, shows in this place and in the page language;
  6. a dice roll against the placement's `share_percent` (the density) says yes for this page view.
"""
from __future__ import annotations

import random
from datetime import date

from django.db.models import F, Q
from django.utils import timezone

from apps.ads.models import FORBIDDEN_SURFACES, SURFACES, AdCreative, AdDailyStat, AdPlacement

FLAG = "ads"
FEATURE_AD_FREE = "ad_free"


def master_on(user) -> bool:
    from apps.core.flags import is_enabled

    return is_enabled(FLAG, user=user, default=False)


def is_ad_free(user) -> bool:
    """True when the user's plan carries the `ad_free` catalogue feature. A plan nobody has approved yet counts as
    ad-free too (the entitlement layer then says "not limited"), so an unapproved price list never shows ads."""
    from apps.payments import entitlements

    try:
        resolved = entitlements.resolve(entitlements.pick_subject(user, FEATURE_AD_FREE), FEATURE_AD_FREE)
    except Exception:
        return True  # when in doubt, no ads
    return resolved.value is True


def surface_error(surface: str) -> str | None:
    """None when the surface may carry ads, else why not."""
    if surface in FORBIDDEN_SURFACES:
        return "forbidden"
    if surface not in SURFACES:
        return "unknown"
    return None


def _live(qs, now):
    return (qs.filter(status=AdCreative.ACTIVE, approved_by__isnull=False)
            .filter(Q(starts_at__isnull=True) | Q(starts_at__lte=now))
            .filter(Q(ends_at__isnull=True) | Q(ends_at__gt=now)))


def _pick(creatives: list, count: int, rng) -> list:
    """Weighted pick without repeats."""
    pool = list(creatives)
    chosen = []
    while pool and len(chosen) < count:
        total = sum(c.weight for c in pool)
        roll, upto = rng.uniform(0, total), 0.0
        pick = pool[-1]  # a roll past the end (rounding) takes the last one, so the loop always makes progress
        for c in pool:
            upto += c.weight
            if roll <= upto:
                pick = c
                break
        chosen.append(pick)
        pool.remove(pick)
    return chosen


def _present(creative: AdCreative, lang: str, surface: str, request=None) -> dict:
    ar = lang == "ar"
    image = creative.image.url if creative.image else ""
    if image and request is not None:
        image = request.build_absolute_uri(image)
    return {
        "id": creative.pk,
        "advertiser": creative.advertiser_name,
        "title": creative.title_ar if ar else creative.title_en,
        "body": creative.body_ar if ar else creative.body_en,
        "cta": creative.cta_ar if ar else creative.cta_en,
        "image": image,
        "image_alt": (creative.image_alt_ar if ar else creative.image_alt_en) or creative.advertiser_name,
        "click_path": f"/api/v1/ads/click/{creative.pk}/?surface={surface}",
        "sponsored": True,
    }


def serve(user, surface: str, lang: str, request=None, rng=None, now=None) -> list[dict]:
    """The ads for one page view. Empty when anything above fails."""
    rng = rng or random
    now = now or timezone.now()
    lang = "ar" if lang == "ar" else "en"
    if surface_error(surface) or not master_on(user):
        return []
    placement = AdPlacement.objects.filter(surface=surface, enabled=True).first()
    if placement is None or is_ad_free(user):
        return []
    if placement.share_percent < 100 and rng.uniform(0, 100) >= placement.share_percent:
        return []
    candidates = [c for c in _live(AdCreative.objects.all(), now)
                  if surface in (c.surfaces or []) and lang in c.languages()]
    return [_present(c, lang, surface, request) for c in _pick(candidates, placement.max_per_view, rng)]


def _bump(creative_id: int, surface: str, field: str, today: date | None = None) -> None:
    today = today or timezone.localdate()
    stat, _ = AdDailyStat.objects.get_or_create(creative_id=creative_id, day=today, surface=surface)
    AdDailyStat.objects.filter(pk=stat.pk).update(**{field: F(field) + 1})


def record(creative_id: int, surface: str, field: str, now=None) -> bool:
    """Count one impression or click. False (and nothing counted) unless the creative is live in that place."""
    if field not in ("impressions", "clicks") or surface_error(surface):
        return False
    now = now or timezone.now()
    creative = _live(AdCreative.objects.filter(pk=creative_id), now).first()
    if creative is None or surface not in (creative.surfaces or []):
        return False
    _bump(creative.pk, surface, field)
    return True

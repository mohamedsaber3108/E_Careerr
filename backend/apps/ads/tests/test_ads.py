"""FT-17: ads are admin-controlled, OFF by default, never in a CV, an interview or Rashid's chat."""
import datetime
from types import SimpleNamespace
from unittest import mock

import pytest
from django.contrib import admin as dj_admin
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.ads import services
from apps.ads.admin import AdCreativeAdmin
from apps.ads.models import (FORBIDDEN_SURFACES, SURFACES, AdCreative, AdDailyStat, AdPlacement,
                             validate_image_size, validate_target_url)
from apps.core.models import FeatureFlag
from apps.payments.models import Feature, Plan, PlanFeature, Subscription

User = get_user_model()
pytestmark = pytest.mark.django_db
SERVE = "/api/v1/ads/serve/"
NOW = timezone.now()


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _flag(on=True):
    FeatureFlag.objects.update_or_create(key="ads", defaults={"label": "ads", "is_enabled": on})
    cache.clear()


def _place(surface="dashboard", **kw):
    kw.setdefault("enabled", True)
    AdPlacement.objects.filter(surface=surface).update(**kw)


@pytest.fixture
def admin_user():
    return User.objects.create_user(email="ads-admin@example.test", password="pw-12345-Ok", role="admin", is_staff=True)


@pytest.fixture
def user():
    return User.objects.create_user(email="ads-user@example.test", password="pw-12345-Ok")


def _ad(admin_user, **over):
    values = dict(advertiser_name="Acme Learning", title_en="Learn SQL", title_ar="تعلّم SQL", body_en="A short course.",
                  body_ar="دورة قصيرة.", cta_en="See course", cta_ar="شاهد الدورة", target_url="https://acme.example/sql",
                  surfaces=["dashboard"], status=AdCreative.ACTIVE, approved_by=admin_user, approved_at=NOW)
    values.update(over)
    return AdCreative.objects.create(**values)


def _client(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


def _plans(user, ad_free_on_user_plan):
    """Free plan: ads shown. Pro plan: ad-free. The user is on Pro when `ad_free_on_user_plan`."""
    feature = Feature.objects.get(key="ad_free")
    free = Plan.objects.create(slug="individual-free", name_en="Free", audience="individual", is_public=True, sort=0)
    pro = Plan.objects.create(slug="individual-pro", name_en="Pro", audience="individual", is_public=True, sort=1)
    PlanFeature.objects.create(plan=free, feature=feature, value_json=False)
    PlanFeature.objects.create(plan=pro, feature=feature, value_json=True)
    if ad_free_on_user_plan:
        Subscription.objects.create(subject_type="user", subject_id=str(user.pk), plan=pro, status="active",
                                    current_period_end=timezone.now() + datetime.timedelta(days=5))


# ---- everything starts OFF -------------------------------------------------------------------------------------

def test_the_master_switch_and_every_placement_start_off_and_the_catalogue_row_exists():
    row = FeatureFlag.objects.get(key="ads")
    assert row.is_enabled is False and row.category == "platform"
    assert set(AdPlacement.objects.values_list("surface", flat=True)) == set(SURFACES)
    assert not AdPlacement.objects.filter(enabled=True).exists()
    assert Feature.objects.get(key="ad_free").type == "bool"
    assert FeatureFlag.objects.get(key="ad_free").is_enabled is True
    assert AdCreative.objects.count() == 0


def test_the_serve_route_is_closed_while_the_master_switch_is_off(user):
    assert _client(user).get(SERVE, {"surface": "dashboard"}).status_code == 403
    FeatureFlag.objects.filter(key="ads").delete()  # no row behaves the same
    cache.clear()
    assert _client(user).get(SERVE, {"surface": "dashboard"}).status_code == 403


def test_candidate_200_employer_403_anonymous_401(user):
    _flag()
    assert _client(user).get(SERVE, {"surface": "dashboard"}).status_code == 200
    employer = User.objects.create_user(email="ads-emp@example.test", password=None, role="employer")
    assert _client(employer).get(SERVE, {"surface": "dashboard"}).status_code == 403
    assert APIClient().get(SERVE, {"surface": "dashboard"}).status_code == 401


# ---- never in a CV, an interview, Rashid's chat or the apply flow ----------------------------------------------

@pytest.mark.parametrize("surface", FORBIDDEN_SURFACES)
def test_a_forbidden_place_is_refused_by_every_endpoint(user, admin_user, surface):
    _flag()
    c = _client(user)
    r = c.get(SERVE, {"surface": surface})
    assert r.status_code == 400, r.json()
    assert r.json()["errors"]["code"] == "surface_forbidden", r.json()
    ad = _ad(admin_user)
    assert c.post("/api/v1/ads/impression/", {"creative": ad.pk, "surface": surface}, format="json").status_code == 400
    assert APIClient().get(f"/api/v1/ads/click/{ad.pk}/", {"surface": surface}).status_code == 400
    assert not AdDailyStat.objects.exists()


def test_an_unknown_place_is_refused(user):
    _flag()
    r = _client(user).get(SERVE, {"surface": "somewhere"})
    assert r.status_code == 400 and r.json()["errors"]["code"] == "surface_unknown"


def test_no_forbidden_place_is_an_allowed_place_and_no_placement_can_be_made_for_one():
    assert not set(SURFACES) & set(FORBIDDEN_SURFACES)
    assert set(AdPlacement._meta.get_field("surface").choices[i][0] for i in range(len(SURFACES))) == set(SURFACES)
    assert not AdPlacement.objects.filter(surface__in=FORBIDDEN_SURFACES).exists()


def test_a_creative_cannot_be_saved_for_a_forbidden_place(admin_user):
    for surface in ("cv", "interview", "rashid", "rashid_chat", "apply"):
        ad = AdCreative(advertiser_name="A", title_en="t", title_ar="ع", body_en="b", body_ar="ب", cta_en="c", cta_ar="ز",
                        target_url="https://a.example/x", surfaces=["dashboard", surface])
        with pytest.raises(ValidationError) as caught:
            ad.full_clean()
        assert "surfaces" in caught.value.message_dict


# ---- the plan: paid plans see no ads ---------------------------------------------------------------------------

def test_a_free_plan_user_sees_the_ad_and_a_paid_plan_user_does_not(user, admin_user):
    _flag()
    _place()
    _ad(admin_user)
    _plans(user, ad_free_on_user_plan=False)
    assert len(_client(user).get(SERVE, {"surface": "dashboard"}).json()["data"]["ads"]) == 1
    paid = User.objects.create_user(email="ads-paid@example.test", password="pw-12345-Ok")
    Subscription.objects.create(subject_type="user", subject_id=str(paid.pk), plan=Plan.objects.get(slug="individual-pro"),
                                status="active", current_period_end=timezone.now() + datetime.timedelta(days=5))
    cache.clear()
    assert _client(paid).get(SERVE, {"surface": "dashboard"}).json()["data"]["ads"] == []


def test_a_plan_value_nobody_approved_yet_means_no_ads(user, admin_user):
    from apps.payments.entitlements import SUGGESTED_SOURCE

    _flag()
    _place()
    _ad(admin_user)
    _plans(user, ad_free_on_user_plan=False)
    PlanFeature.objects.filter(plan__slug="individual-free", feature__key="ad_free").update(source=SUGGESTED_SOURCE)
    assert _client(user).get(SERVE, {"surface": "dashboard"}).json()["data"]["ads"] == []


# ---- what is served --------------------------------------------------------------------------------------------

@pytest.fixture
def live(user, admin_user):
    _flag()
    _place()
    _plans(user, ad_free_on_user_plan=False)
    return user


def _served(u, surface="dashboard", lang="en"):
    return _client(u).get(SERVE, {"surface": surface, "lang": lang}).json()["data"]["ads"]


def test_an_approved_active_ad_is_served_with_the_sponsored_flag_and_a_click_path(live, admin_user):
    ad = _ad(admin_user)
    ads = _served(live)
    assert len(ads) == 1
    assert ads[0]["title"] == "Learn SQL" and ads[0]["cta"] == "See course" and ads[0]["sponsored"] is True
    assert ads[0]["click_path"] == f"/api/v1/ads/click/{ad.pk}/?surface=dashboard"
    assert "target_url" not in ads[0]  # the page never sees the advertiser address, only the click path


def test_arabic_page_gets_the_arabic_words(live, admin_user):
    _ad(admin_user)
    ads = _served(live, lang="ar")
    assert ads[0]["title"] == "تعلّم SQL" and ads[0]["cta"] == "شاهد الدورة"


def test_a_placement_that_is_off_serves_nothing(live, admin_user):
    _ad(admin_user, surfaces=["dashboard", "for_you"])
    assert _served(live, "for_you") == []  # the for_you placement was never switched on
    _place(enabled=False)
    assert _served(live) == []


def test_an_ad_for_another_place_or_language_is_not_served(live, admin_user):
    _ad(admin_user, surfaces=["job_detail"])
    assert _served(live) == []
    AdCreative.objects.all().delete()
    _ad(admin_user, language="ar", title_en="", body_en="", cta_en="")
    assert _served(live, lang="en") == [] and len(_served(live, lang="ar")) == 1


@pytest.mark.parametrize("over", [
    {"status": AdCreative.DRAFT, "approved_by": None, "approved_at": None},
    {"status": AdCreative.PAUSED},
    {"status": AdCreative.ENDED},
    {"starts_at": NOW + datetime.timedelta(days=1)},
    {"ends_at": NOW - datetime.timedelta(seconds=1)},
])
def test_an_ad_that_is_not_live_is_not_served(live, admin_user, over):
    _ad(admin_user, **over)
    assert _served(live) == []


def test_an_active_ad_with_no_approver_is_never_served_even_if_saved_around_the_checks(live, admin_user):
    AdCreative.objects.create(advertiser_name="X", title_en="t", body_en="b", cta_en="c", title_ar="ع", body_ar="ب",
                              cta_ar="ز", target_url="https://x.example/a", surfaces=["dashboard"], status="active")
    assert _served(live) == []


def test_density_the_most_ads_per_view_and_the_share_of_views(live, admin_user):
    for n in range(4):
        _ad(admin_user, advertiser_name=f"A{n}", target_url=f"https://a{n}.example/x")
    assert len(_served(live)) == 1  # max_per_view defaults to 1
    _place(max_per_view=3)
    ads = _served(live)
    assert len(ads) == 3 and len({a["id"] for a in ads}) == 3  # no repeats in one view
    rng = mock.Mock(uniform=mock.Mock(return_value=99.0))
    _place(share_percent=50)
    assert services.serve(live, "dashboard", "en", rng=rng) == []  # the roll is 99 of 100: this view shows none
    rng.uniform.return_value = 10.0  # inside the share; also past the weights, which must still pick without looping
    assert len(services.serve(live, "dashboard", "en", rng=rng)) == 3


def test_a_heavier_weight_shows_more_often(live, admin_user):
    _ad(admin_user, advertiser_name="Light", target_url="https://light.example/x", weight=1)
    _ad(admin_user, advertiser_name="Heavy", target_url="https://heavy.example/x", weight=9)
    import random

    rng = random.Random(7)
    counts = {"Light": 0, "Heavy": 0}
    for _ in range(400):
        counts[services.serve(live, "dashboard", "en", rng=rng)[0]["advertiser"]] += 1
    assert counts["Heavy"] > counts["Light"] * 3


# ---- the address must be safe ---------------------------------------------------------------------------------

@pytest.mark.parametrize("url", ["http://acme.example/x", "javascript:alert(1)", "https://user:pw@acme.example/x",
                                 "https://localhost/x", "ftp://acme.example/x", "https://", "acme.example"])
def test_unsafe_target_addresses_are_refused(url):
    with pytest.raises(ValidationError):
        validate_target_url(url)


def test_an_intermediary_job_site_cannot_be_advertised():
    from apps.verification.models import BlockedDomain

    BlockedDomain.objects.get_or_create(domain="indeed.com", defaults={"reason": "intermediary"})
    for url in ("https://www.indeed.com/jobs", "https://uk.indeed.com/x"):
        with pytest.raises(ValidationError):
            validate_target_url(url)
    validate_target_url("https://acme.example/sql")


def test_an_active_creative_needs_an_approver_and_complete_words_for_its_languages(admin_user):
    ad = AdCreative(advertiser_name="A", title_en="t", body_en="b", cta_en="c", target_url="https://a.example/x",
                    language="both", surfaces=["dashboard"], status="active")
    with pytest.raises(ValidationError) as caught:
        ad.full_clean()
    assert {"status", "title_ar", "body_ar", "cta_ar"} <= set(caught.value.message_dict)
    ad.language = "en"
    ad.approved_by = admin_user
    ad.full_clean()


def test_dates_and_image_size_are_checked():
    ad = AdCreative(advertiser_name="A", title_en="t", body_en="b", cta_en="c", target_url="https://a.example/x",
                    language="en", starts_at=NOW, ends_at=NOW - datetime.timedelta(days=1))
    with pytest.raises(ValidationError) as caught:
        ad.full_clean()
    assert "ends_at" in caught.value.message_dict
    with pytest.raises(ValidationError):
        validate_image_size(SimpleNamespace(size=2 * 1024 * 1024))
    validate_image_size(SimpleNamespace(size=1024))


# ---- counting and clicking -------------------------------------------------------------------------------------

def test_an_impression_is_counted_once_per_call_for_a_live_ad_in_its_place(live, admin_user):
    ad = _ad(admin_user)
    c = _client(live)
    for _ in range(2):
        assert c.post("/api/v1/ads/impression/", {"creative": ad.pk, "surface": "dashboard"}, format="json").json()["data"]["counted"] is True
    stat = AdDailyStat.objects.get(creative=ad, surface="dashboard")
    assert (stat.impressions, stat.clicks) == (2, 0) and AdDailyStat.objects.count() == 1


def test_nothing_is_counted_for_an_ad_that_is_not_live_or_not_in_that_place(live, admin_user):
    paused = _ad(admin_user, status=AdCreative.PAUSED)
    elsewhere = _ad(admin_user, advertiser_name="B", target_url="https://b.example/x", surfaces=["job_detail"])
    c = _client(live)
    assert c.post("/api/v1/ads/impression/", {"creative": paused.pk, "surface": "dashboard"}, format="json").json()["data"]["counted"] is False
    assert c.post("/api/v1/ads/impression/", {"creative": elsewhere.pk, "surface": "dashboard"}, format="json").json()["data"]["counted"] is False
    assert c.post("/api/v1/ads/impression/", {"creative": "x", "surface": "dashboard"}, format="json").status_code == 400
    assert not AdDailyStat.objects.exists()


def test_a_click_counts_and_goes_to_the_advertiser_without_a_sign_in(live, admin_user):
    ad = _ad(admin_user)
    r = APIClient().get(f"/api/v1/ads/click/{ad.pk}/", {"surface": "dashboard"})
    assert r.status_code == 302 and r["Location"] == "https://acme.example/sql"
    assert AdDailyStat.objects.get(creative=ad).clicks == 1


def test_a_click_on_a_dead_ad_goes_nowhere_and_the_master_switch_closes_it(live, admin_user):
    ad = _ad(admin_user, status=AdCreative.ENDED)
    assert APIClient().get(f"/api/v1/ads/click/{ad.pk}/", {"surface": "dashboard"}).status_code == 404
    live_ad = _ad(admin_user, advertiser_name="B", target_url="https://b.example/x")
    _flag(False)
    # refused while the master switch is off (an anonymous caller is answered 401 by the auth layer, a signed-in one 403)
    assert APIClient().get(f"/api/v1/ads/click/{live_ad.pk}/", {"surface": "dashboard"}).status_code in (401, 403)
    assert not AdDailyStat.objects.exists()


def test_the_stats_store_counts_and_no_person():
    names = {f.name for f in AdDailyStat._meta.get_fields()}
    assert names == {"id", "creative", "day", "surface", "impressions", "clicks"}


# ---- the admin ------------------------------------------------------------------------------------------------

def _request(admin_user):
    request = RequestFactory().post("/admin/ads/adcreative/")
    request.user = admin_user
    return request


def test_the_approve_action_sets_the_approver_and_audits_it(admin_user):
    ad = _ad(admin_user, status=AdCreative.DRAFT, approved_by=None, approved_at=None)
    model_admin = AdCreativeAdmin(AdCreative, dj_admin.site)
    with mock.patch("apps.ads.admin.messages"), mock.patch("apps.core.audit.record_strict") as audit:
        model_admin.approve_and_activate(_request(admin_user), AdCreative.objects.filter(pk=ad.pk))
    ad.refresh_from_db()
    assert ad.status == "active" and ad.approved_by == admin_user and ad.approved_at is not None
    assert audit.call_args.kwargs["action"] == "ads.creative.status"
    assert audit.call_args.kwargs["before"] == {"status": "draft"} and audit.call_args.kwargs["after"] == {"status": "active"}


def test_an_incomplete_creative_cannot_be_approved(admin_user):
    ad = AdCreative.objects.create(advertiser_name="A", title_en="t", target_url="https://a.example/x", surfaces=["dashboard"])
    model_admin = AdCreativeAdmin(AdCreative, dj_admin.site)
    with mock.patch("apps.ads.admin.messages") as msg, mock.patch("apps.core.audit.record_strict"):
        model_admin.approve_and_activate(_request(admin_user), AdCreative.objects.filter(pk=ad.pk))
    ad.refresh_from_db()
    assert ad.status == "draft" and msg.error.called


def test_pause_and_end_actions(admin_user):
    ad = _ad(admin_user)
    model_admin = AdCreativeAdmin(AdCreative, dj_admin.site)
    with mock.patch("apps.ads.admin.messages"), mock.patch("apps.core.audit.record_strict"):
        model_admin.pause(_request(admin_user), AdCreative.objects.filter(pk=ad.pk))
        ad.refresh_from_db()
        assert ad.status == "paused"
        model_admin.end(_request(admin_user), AdCreative.objects.filter(pk=ad.pk))
        ad.refresh_from_db()
        assert ad.status == "ended"


def test_placements_cannot_be_added_or_deleted_in_the_admin(admin_user):
    model_admin = dj_admin.site._registry[AdPlacement]
    request = _request(admin_user)
    assert model_admin.has_add_permission(request) is False
    assert model_admin.has_delete_permission(request) is False
    assert dj_admin.site.is_registered(AdCreative) and dj_admin.site.is_registered(AdDailyStat)

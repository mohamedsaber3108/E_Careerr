"""Spec 03 task 9: company aliases, identity conflicts, alias-aware dedup."""
from django.test import TestCase

from apps.jobs.company_resolution import CompanyResolutionService, normalize_domain
from apps.jobs.models import Company, CompanyAlias, CompanyIdentityConflict


class AliasResolutionTests(TestCase):
    def setUp(self):
        self.resolver = CompanyResolutionService()
        self.acme = Company.objects.create(name="Acme", slug="acme", domain="acme.com")

    def test_domain_alias_resolves_to_company(self):
        CompanyAlias.objects.create(company=self.acme, kind="domain", value="acme.eg")
        r = self.resolver.resolve(platform="lever", tenant_slug="acme-eg", company_domain="www.ACME.eg")
        self.assertEqual(r.company, self.acme)
        self.assertEqual(r.matched_by, "domain")
        self.assertFalse(r.created)

    def test_name_alias_resolves_without_domain(self):
        CompanyAlias.objects.create(company=self.acme, kind="name", value="acme egypt")
        r = self.resolver.resolve(platform="lever", tenant_slug="x1", company_name="ACME Egypt LLC")
        self.assertEqual(r.company, self.acme)
        self.assertEqual(r.matched_by, "alias")
        self.assertEqual(Company.objects.count(), 1)

    def test_conflict_recorded_once_and_stronger_signal_wins(self):
        other = Company.objects.create(name="Acme Egypt", slug="acme-egypt")
        CompanyAlias.objects.create(company=other, kind="name", value="acme egypt")
        for _ in range(2):
            r = self.resolver.resolve(platform="lever", tenant_slug="acme-egypt-lever",
                                      company_name="Acme Egypt", company_domain="acme.com")
        self.assertEqual(r.company, self.acme)
        rows = CompanyIdentityConflict.objects.all()
        self.assertEqual(rows.count(), 1)
        c = rows[0]
        self.assertEqual((c.company, c.other_company, c.status), (self.acme, other, "open"))
        self.assertEqual(c.reason, "domain_vs_name")

    def test_no_conflict_when_signals_agree(self):
        r = self.resolver.resolve(platform="lever", tenant_slug="acme", company_name="Acme",
                                  company_domain="acme.com")
        self.assertEqual(r.company, self.acme)
        self.assertEqual(CompanyIdentityConflict.objects.count(), 0)

    def test_normalize_domain(self):
        self.assertEqual(normalize_domain("https://www.Acme.com/careers?x=1"), "acme.com")


class AliasDedupTests(TestCase):
    def test_identity_keys_include_aliases(self):
        from apps.scraper.pipeline.deduplicator import company_identity_keys

        a = Company.objects.create(name="Acme Inc", slug="acme")
        b = Company.objects.create(name="Acme Egypt", slug="acme-egypt")
        CompanyAlias.objects.create(company=a, kind="name", value="acme egypt")
        self.assertTrue(company_identity_keys(a) & company_identity_keys(b))
        self.assertFalse(company_identity_keys(b) & {"acme"})


class ClaimAliasDomainTests(TestCase):
    def test_alias_domain_counts_as_known_domain_but_free_mail_never_does(self):
        from apps.jobs.company_claim import CompanyClaimService

        acme = Company.objects.create(name="Acme", slug="acme", domain="acme.com")
        CompanyAlias.objects.create(company=acme, kind="domain", value="acme.eg")
        svc = CompanyClaimService()
        ok = svc.evaluate_corporate_email(company=acme, claimant_email="sara@acme.eg")
        other = svc.evaluate_corporate_email(company=acme, claimant_email="sara@elsewhere.eg")
        self.assertGreater(ok.confidence, other.confidence)

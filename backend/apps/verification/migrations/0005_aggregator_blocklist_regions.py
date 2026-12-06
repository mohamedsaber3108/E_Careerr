"""Aggregator blocklist completeness for Egypt, the Gulf and global boards (additive data only).

Migrations 0003 and 0004 are not edited. This one adds well-known aggregators, reposting boards and classifieds that
were missing, plus brand wildcards (`indeed.*`) so country domains such as indeed.com.eg, indeed.ae or indeed.co.uk
are covered without listing each one (see `verification.models._matches_brand`; a bare `indeed.com` entry only covers
that domain and its subdomains).

`BlockedDomain` has no category column, so each reason reads "<category>: <note>". Only domains known to be job
aggregators, reposting boards or classifieds that host or redirect applications are listed.
Reverse removes only rows this migration created (rows that already existed are left alone).
"""
from django.db import migrations

AGG = "Job aggregator"
REG = "Regional aggregator"
CLS = "Classifieds with job listings"

NEW_BLOCKED = [
    # --- brand wildcards: every country domain of a global aggregator (indeed.com.eg, indeed.ae, ...)
    ("indeed.*", f"{AGG}: all Indeed country domains (indeed.com.eg, indeed.ae, indeed.co.uk, ...)"),
    ("glassdoor.*", f"{AGG}: all Glassdoor country domains"),
    ("monster.*", f"{AGG}: all Monster country domains"),
    ("ziprecruiter.*", f"{AGG}: all ZipRecruiter country domains"),
    ("careerjet.*", f"{AGG}: all Careerjet country domains (careerjet.com.eg, careerjet.ae, ...)"),
    ("jooble.*", f"{AGG}: all Jooble country domains (eg.jooble.org is covered by jooble.org)"),
    ("adzuna.*", f"{AGG}: all Adzuna country domains"),
    ("simplyhired.*", f"{AGG}: all SimplyHired country domains"),
    ("jobrapido.*", f"{AGG}: all Jobrapido country domains"),
    ("linkedin.*", "Professional network: all LinkedIn country domains; apply happens on LinkedIn or redirects"),
    # --- Egypt
    ("jobzella.com", f"{REG}: Egyptian job board"),
    ("olx.com.eg", f"{CLS}: OLX Egypt job ads"),
    ("wuzzuf.*", f"{REG}: Wuzzuf on any country domain (wuzzuf.net and wuzzuf.com are already listed)"),
    # --- Gulf and wider MENA
    ("drjobpro.com", f"{REG}: DrJobPro, Gulf and MENA job board"),
    ("laimoon.com", f"{REG}: Laimoon, MENA job and course aggregator"),
    ("monstergulf.com", f"{REG}: Monster Gulf"),
    ("naukrigulf.*", f"{REG}: NaukriGulf on any country domain"),
    ("gulftalent.*", f"{REG}: GulfTalent on any country domain"),
    ("bayt.net", f"{REG}: Bayt alternate domain"),
    ("akhtaboot.*", f"{REG}: Akhtaboot on any country domain"),
    ("tanqeeb.*", f"{REG}: Tanqeeb job search engine on any country domain"),
    ("dubizzle.*", f"{CLS}: Dubizzle on any country domain"),
    # --- global aggregators and reposting boards
    ("jora.com", f"{AGG}: Jora (Seek group)"),
    ("neuvoo.com", f"{AGG}: Neuvoo, now Talent.com"),
    ("jobted.com", f"{AGG}: job search engine"),
    ("jobisjob.com", f"{AGG}: job search engine"),
    ("jobijoba.com", f"{AGG}: job search engine"),
    ("jobtome.com", f"{AGG}: job search engine"),
    ("jobsora.com", f"{AGG}: job search engine"),
    ("joblift.com", f"{AGG}: job search engine"),
    ("whatjobs.com", f"{AGG}: job search engine"),
    ("recruit.net", f"{AGG}: job search engine"),
    ("lensa.com", f"{AGG}: job search engine"),
    ("juju.com", f"{AGG}: job search engine"),
    ("jobs2careers.com", f"{AGG}: job search engine"),
    ("learn4good.com", f"{AGG}: job listing aggregator"),
    ("bebee.com", f"{AGG}: beBee, job reposting network"),
    ("mitula.com", f"{AGG}: Mitula, classifieds and job search engine"),
]


def forwards(apps, schema_editor):
    BlockedDomain = apps.get_model("verification", "BlockedDomain")
    for domain, reason in NEW_BLOCKED:
        BlockedDomain.objects.get_or_create(domain=domain, defaults={"reason": reason, "is_active": True})


def backwards(apps, schema_editor):
    """Remove only what this migration added: a row is ours when its domain and reason match what we wrote."""
    BlockedDomain = apps.get_model("verification", "BlockedDomain")
    for domain, reason in NEW_BLOCKED:
        BlockedDomain.objects.filter(domain=domain, reason=reason).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("verification", "0004_populate_additional_blocked_domains"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]

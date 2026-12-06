# Aggregator blocklist (never an aggregator Apply link)

Table `verification_blocked_domain` (`BlockedDomain`), read by `verification.models.is_blocked_domain` (cached 5
minutes; the admin API clears the cache). Matching: an entry blocks the domain and every subdomain (`m.`, `www.`, `eg.`,
`jobs.`). A brand wildcard `brand.*` blocks `brand.<suffix>` and its subdomains for a country code (`.ae`), `com`, `net`,
`org`, or `com`/`co`/`net`/`org` plus a country code (`.com.eg`, `.co.uk`). `indeed.example.com`, `monster.energy` and
`notindeed.com` are not matched.

## Covered before this change

- Migration 0003: linkedin.com, indeed.com, glassdoor.com, ziprecruiter.com, monster.com, careerbuilder.com, dice.com,
  simplyhired.com, snagajob.com, bayt.com, wuzzuf.net, wuzzuf.com, gulftalent.com, naukri.com, naukrigulf.com,
  seek.com.au, seek.com, reed.co.uk, akhtaboot.com, tanqeeb.com, dubizzle.com, jobgenie.com, facebook.com, twitter.com,
  instagram.com.
- Migration 0004: wellfound.com, jooble.org, talent.com, careerjet.com, careerjet.com.eg, jobrapido.com, adzuna.com,
  reed.com, forasna.com, mihnati.com, jobberman.com, brightermonday.com, myjobmag.com, careers24.com, pnet.co.za.
- Gap: a plain `indeed.com` entry did not cover `indeed.com.eg`, `indeed.ae` or `indeed.co.uk`, and the same for the
  other global brands.

## Added by migration 0005 (`0005_aggregator_blocklist_regions`, additive, reversible)

Brand wildcards: indeed.\*, glassdoor.\*, monster.\*, ziprecruiter.\*, careerjet.\*, jooble.\*, adzuna.\*,
simplyhired.\*, jobrapido.\*, linkedin.\*.
Egypt: jobzella.com, olx.com.eg (classifieds), wuzzuf.\*.
Gulf and MENA: drjobpro.com, laimoon.com, monstergulf.com, bayt.net, naukrigulf.\*, gulftalent.\*, akhtaboot.\*,
tanqeeb.\*, dubizzle.\*.
Global reposting boards: jora.com, neuvoo.com, jobted.com, jobisjob.com, jobijoba.com, jobtome.com, jobsora.com,
joblift.com, whatjobs.com, recruit.net, lensa.com, juju.com, jobs2careers.com, learn4good.com, bebee.com, mitula.com.
Each row's reason reads "<category>: <note>" (the table has no category column). Reverse deletes only rows whose domain
and reason still match what 0005 wrote. Wuzzuf, Forasna, Bayt, Akhtaboot, NaukriGulf, GulfTalent, Tanqeeb, Jooble,
Talent.com, Adzuna, Careerjet, SimplyHired, Monster, Glassdoor, ZipRecruiter and LinkedIn from the request were already
listed or are now covered by a wildcard.

Not added because not confident they are aggregators: StepStone, Totaljobs, CV-Library, Workopolis, Trovit.

## Admin control

Console API (new): `GET/POST /admin-api/blocklist/domains/`, `DELETE /admin-api/blocklist/domains/<uuid>/`.
Read needs `sources.view`; add and remove need `sources.manage`; both need a reason and write `blocklist.add` or
`blocklist.remove`. Entries must look like a domain or a `brand.*`, a public suffix is refused, and an entry that would
block an ATS host (known list or `ApprovedATS`, or a first-level host of one such as boards.greenhouse.io) is refused.
Django admin (`verification/admin.py`) still works for bulk edits but takes no reason. There is no console screen for
the blocklist yet; the API is ready for one.

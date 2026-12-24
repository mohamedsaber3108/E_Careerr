"""
Scraper Orchestrator

Manages scraper execution with:
- Configurable schedule per source (cron field)
- Rate limiting per ATS platform
- Error tracking + PipelineHealth updates
- Auto-disable failing sources after N failures
"""
import logging
import re
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
from croniter import croniter

from celery import shared_task
from django.utils import timezone

from apps.jobs.models import Job, Source, Company
from apps.jobs.company_resolution import company_resolver
from apps.core.models import PipelineHealth, PlatformConfig

from .ats import (
    greenhouse, lever, ashby, bamboohr, workday,
    smartrecruiters, workable, teamtailor, eightfold, icims,
    oracle, sap, recruitee, personio, jobvite, breezy,
    pinpoint, rippling, freshteam, manatal, join, gem, polymer, comeet, jobscore,
)
from .source_secret import connector_slug, public_slug
from .pipeline.url_resolver import is_direct_company_url, verify_url_live
from .pipeline.legitimacy import calculate_legitimacy_score, assess_job
from .pipeline.deduplicator import (
    generate_job_hash, generate_job_slug, dedup_verdict, normalize_title_for_dedup, dedup_seniority, levels_compatible,
)
from .pipeline.normalizer import (
    normalize_employment_type,
    normalize_experience_level,
    infer_work_arrangement,
    normalize_location,
    normalize_seniority,
    build_provenance,
    resolve_salary_currency,
)
from .pipeline.contract import NormalizedJob
from .pipeline.enrich import fill_missing
from .pipeline.text import to_plain
from apps.skills.job_skills import store as store_job_skills

# Import verification engine
from apps.verification.engine import VerificationEngine
from apps.verification.stages import ATSFingerprintStage

logger = logging.getLogger(__name__)


class ScraperOrchestrator:
    """
    Orchestrates scraper execution with advanced features.
    
    Features:
    - Configurable schedule per source (cron field)
    - Rate limiting per ATS platform
    - Error tracking + PipelineHealth updates
    - Auto-disable failing sources after N failures
    """
    
    # Default rate limits (requests per minute per platform)
    RATE_LIMITS = {
        'greenhouse': 10,
        'lever': 10,
        'ashby': 5,
        'bamboohr': 5,
        'workday': 2,
        'smartrecruiters': 10,
        'workable': 10,
        'teamtailor': 10,
        'eightfold': 5,
        'icims': 3,
    }
    
    # Maximum consecutive failures before auto-disable
    MAX_FAILURES = 5
    
    def __init__(self):
        self._rate_limit_tracker: Dict[str, List[datetime]] = {}
        self._failure_tracker: Dict[str, int] = {}
    
    def should_scrape_source(self, source: Source) -> bool:
        """
        Check if a source should be scraped based on its schedule.
        
        Args:
            source: Source instance
            
        Returns:
            True if should scrape, False otherwise
        """
        if not source.is_active:
            return False
        
        # Cron or "every 30m" interval, read from the database on each call (no restart needed)
        from .schedule import is_due

        try:
            return is_due(source.schedule_cron, source.last_run_at)
            
        except Exception as e:
            logger.error(f"Failed to check schedule for source {source.id}: {e}")
            return False
    
    def check_rate_limit(self, platform: str, rate_limit_override: Optional[int] = None) -> bool:
        """
        Check if we can make a request for a platform.
        
        Args:
            platform: ATS platform name
            rate_limit_override: a specific Source's rate_limit_override field
                (requests/minute), taking priority over the platform default
                when set (§4 source registry audit).
            
        Returns:
            True if request allowed, False if rate limited
        """
        limit = rate_limit_override if rate_limit_override is not None else self.RATE_LIMITS.get(platform, 10)
        current_time = timezone.now()
        
        # Initialize tracker if needed
        if platform not in self._rate_limit_tracker:
            self._rate_limit_tracker[platform] = []
        
        # Clean old entries (older than 1 minute)
        cutoff = current_time - timedelta(minutes=1)
        self._rate_limit_tracker[platform] = [
            t for t in self._rate_limit_tracker[platform] if t > cutoff
        ]
        
        # Check if under limit
        return len(self._rate_limit_tracker[platform]) < limit
    
    def record_request(self, platform: str) -> None:
        """Record a request for rate limiting."""
        if platform not in self._rate_limit_tracker:
            self._rate_limit_tracker[platform] = []
        self._rate_limit_tracker[platform].append(timezone.now())
    
    def record_failure(self, source_id: str) -> bool:
        """
        Record a failure for a source.
        
        Args:
            source_id: Source ID
            
        Returns:
            True if source should be disabled
        """
        if source_id not in self._failure_tracker:
            self._failure_tracker[source_id] = 0
        
        self._failure_tracker[source_id] += 1
        
        return self._failure_tracker[source_id] >= self.MAX_FAILURES
    
    def record_success(self, source_id: str) -> None:
        """Record a success for a source."""
        if source_id in self._failure_tracker:
            self._failure_tracker[source_id] = 0
    
    def should_disable_source(self, source: Source) -> bool:
        """
        Check if a source should be disabled due to failures.
        
        Args:
            source: Source instance
            
        Returns:
            True if should be disabled
        """
        return self._failure_tracker.get(source.id, 0) >= self.MAX_FAILURES
    
    def scrape_source_fetch_only(self, source: Source) -> List[Dict]:
        """Fetch jobs for a source WITHOUT persisting (connector-matrix dry-run).

        Dispatches to the same connector set as scrape_source but skips the
        _process_jobs funnel, so we can probe a connector's raw fetch output
        without writing to the DB.
        """
        platform = source.ats_platform.lower() if source.ats_platform else ''
        company_slug = connector_slug(source)
        dispatch = {
            'greenhouse': greenhouse.fetch_greenhouse_jobs,
            'lever': lever.fetch_lever_jobs,
            'ashby': ashby.fetch_ashby_jobs,
            'bamboohr': bamboohr.fetch_bamboohr_jobs,
            'workday': workday.fetch_workday_jobs,
            'smartrecruiters': smartrecruiters.fetch_smartrecruiters_jobs,
            'workable': workable.fetch_workable_jobs,
            'teamtailor': teamtailor.fetch_teamtailor_jobs,
            'eightfold': eightfold.fetch_eightfold_jobs,
            'icims': icims.fetch_icims_jobs,
            'oracle': oracle.fetch_oracle_jobs,
            'sap': sap.fetch_sap_jobs,
            'recruitee': recruitee.fetch_recruitee_jobs,
            'personio': personio.fetch_personio_jobs,
            'jobvite': jobvite.fetch_jobvite_jobs,
            'breezy': breezy.fetch_breezy_jobs,
            'pinpoint': pinpoint.fetch_pinpoint_jobs,
            'rippling': rippling.fetch_rippling_jobs,
            'freshteam': freshteam.fetch_freshteam_jobs,
            'manatal': manatal.fetch_manatal_jobs,
            'join': join.fetch_join_jobs,
            'gem': gem.fetch_gem_jobs,
            'polymer': polymer.fetch_polymer_jobs,
            'comeet': comeet.fetch_comeet_jobs,
            'jobscore': jobscore.fetch_jobscore_jobs,
        }
        fn = dispatch.get(platform)
        if not fn:
            return []
        try:
            return fn(company_slug) or []
        except Exception as e:
            logger.warning("fetch_only_failed platform=%s error=%s", platform, str(e))
            return []

    def scrape_source(self, source: Source) -> Tuple[List[Dict], int]:
        """
        Scrape jobs from a single source.
        
        Args:
            source: Source instance
            
        Returns:
            Tuple of (jobs, added_count)
        """
        platform = source.ats_platform.lower() if source.ats_platform else ''
        
        # Extract company slug
        company_slug = connector_slug(source)
        
        # Check rate limit (a per-Source override takes priority over the
        # platform-wide default — §4 source registry audit).
        if not self.check_rate_limit(platform, getattr(source, 'rate_limit_override', None)):
            logger.warning(f"Rate limit exceeded for platform {platform}")
            return [], 0
        
        # Fetch jobs based on platform
        jobs = []
        try:
            if platform == 'greenhouse':
                jobs = greenhouse.fetch_greenhouse_jobs(company_slug)
            elif platform == 'lever':
                jobs = lever.fetch_lever_jobs(company_slug)
            elif platform == 'ashby':
                jobs = ashby.fetch_ashby_jobs(company_slug)
            elif platform == 'bamboohr':
                jobs = bamboohr.fetch_bamboohr_jobs(company_slug)
            elif platform == 'workday':
                jobs = workday.fetch_workday_jobs(company_slug)
            elif platform == 'smartrecruiters':
                jobs = smartrecruiters.fetch_smartrecruiters_jobs(company_slug)
            elif platform == 'workable':
                jobs = workable.fetch_workable_jobs(company_slug)
            elif platform == 'teamtailor':
                jobs = teamtailor.fetch_teamtailor_jobs(company_slug)
            elif platform == 'eightfold':
                jobs = eightfold.fetch_eightfold_jobs(company_slug)
            elif platform == 'icims':
                jobs = icims.fetch_icims_jobs(company_slug)
            elif platform == 'oracle':
                jobs = oracle.fetch_oracle_jobs(company_slug)
            elif platform == 'sap':
                jobs = sap.fetch_sap_jobs(company_slug)
            elif platform == 'recruitee':
                jobs = recruitee.fetch_recruitee_jobs(company_slug)
            elif platform == 'personio':
                jobs = personio.fetch_personio_jobs(company_slug)
            elif platform == 'jobvite':
                jobs = jobvite.fetch_jobvite_jobs(company_slug)
            elif platform == 'breezy':
                jobs = breezy.fetch_breezy_jobs(company_slug)
            elif platform == 'pinpoint':
                jobs = pinpoint.fetch_pinpoint_jobs(company_slug)
            elif platform == 'rippling':
                jobs = rippling.fetch_rippling_jobs(company_slug)
            elif platform == 'freshteam':
                jobs = freshteam.fetch_freshteam_jobs(company_slug)
            elif platform == 'manatal':
                jobs = manatal.fetch_manatal_jobs(company_slug)
            elif platform == 'gem':
                jobs = gem.fetch_gem_jobs(company_slug)
            elif platform == 'polymer':
                jobs = polymer.fetch_polymer_jobs(company_slug)
            elif platform == 'comeet':
                jobs = comeet.fetch_comeet_jobs(company_slug)
            elif platform == 'jobscore':
                jobs = jobscore.fetch_jobscore_jobs(company_slug)
            elif platform == 'join':
                jobs = join.fetch_join_jobs(company_slug)
            else:
                logger.warning(f"Unknown platform: {platform}")
                return [], 0
            
            # Record successful request
            self.record_request(platform)
            
        except Exception as e:
            logger.error(f"Failed to scrape source {source.id}: {e}")
            should_disable = self.record_failure(source.id)
            
            if should_disable:
                source.is_active = False
                source.save(update_fields=['is_active'])
                logger.info(f"Source {source.id} disabled due to failures")
            
            return [], 0
        
        # Process jobs
        added = self._process_jobs(jobs, source)
        
        if added > 0:
            self.record_success(source.id)
        
        return jobs, added
    
    def _process_jobs(self, jobs: List[Dict], source: Source) -> int:
        """
        Process scraped jobs and store valid ones.
        
        Args:
            jobs: List of job dictionaries
            source: Source instance
            
        Returns:
            Count of jobs added
        """
        added_count = 0
        blocked_count = 0
        verified_count = 0
        run_started_at = timezone.now()
        
        # Initialize verification engine
        verification_engine = VerificationEngine()
        ats_stage = ATSFingerprintStage()

        # Structured run metrics so a "fetched N / created 0" run is observable
        # instead of silently swallowed (§2/§9/§21).
        from .pipeline.run_metrics import (
            RunMetrics, MISSING_APPLY_URL, NOT_DIRECT_URL, BLOCKED_AGGREGATOR,
            NORMALIZATION_ERROR, LOW_LEGITIMACY, DUPLICATE, PERSISTENCE_ERROR,
            VERIFICATION_ERROR,
        )
        metrics = RunMetrics(
            source=public_slug(getattr(source, 'slug', '')),
            provider=(getattr(source, 'ats_platform', '') or ''),
            fetched=len(jobs),
        )

        max_per_run = getattr(source, 'max_jobs_per_run', None)
        try:
            # 03-scraping task 2: also honour the daily/weekly/global quotas.
            from .ops import run_cap
            max_per_run = run_cap(source)
        except Exception:
            logger.exception("quota_lookup_failed source=%s", getattr(source, 'pk', None))

        for job_data in jobs:
            # §4/§18 bounded-ingestion control: a per-Source cap on jobs
            # PERSISTED (created+updated) in a single run, for a newly-added
            # or scale-tested source. Checked before processing each job so a
            # capped run still reports accurate fetched/rejected counts for
            # jobs it chose not to process, instead of silently truncating.
            if max_per_run is not None and (metrics.created + metrics.updated) >= max_per_run:
                metrics.reject('MAX_JOBS_PER_RUN_CAP', job_data.get('title'))
                continue
            try:
                # 1. Validate apply URL
                apply_url = job_data.get('direct_apply_url') or job_data.get('apply_url')

                if not apply_url:
                    metrics.reject(MISSING_APPLY_URL, job_data.get('title'))
                    continue
                # Had a candidate apply url to evaluate.
                metrics.direct_apply_candidate += 1
                if not is_direct_company_url(apply_url):
                    metrics.reject(NOT_DIRECT_URL, apply_url)
                    continue
                # Passed the direct/moat gate.
                metrics.direct_apply_verified += 1

                # 2. Check ATS fingerprint
                ats_result = ats_stage.run(apply_url)
                if ats_result.platform == "BLOCKED_AGGREGATOR":
                    blocked_count += 1
                    metrics.reject(BLOCKED_AGGREGATOR, apply_url)
                    continue

                # 3. Assess legitimacy — SOURCE TRUST and CONTENT QUALITY are
                #    reported separately (§6). The moat still gates on content
                #    quality (0.4); source trust never buys publication.
                assessment = assess_job(job_data, content_threshold=0.4)
                legitimacy_score = assessment['content_quality']
                legitimacy_flags = assessment['content_flags']

                if not assessment['publishable']:
                    metrics.reject(LOW_LEGITIMACY, {
                        'title': job_data.get('title'),
                        'content_quality': legitimacy_score,
                        'source_trust': assessment['source_trust'],
                        'block_reasons': assessment['block_reasons'],
                        'flags': legitimacy_flags,
                    })
                    continue
                
                # 3b. Map the connector dict into the ONE authoritative
                #     contract (§5) so downstream code never guesses connector
                #     keys. This resolves the REAL employer name instead of the
                #     lowercased board slug (the long-standing company-name bug).
                njob = NormalizedJob.from_connector_dict(job_data, source=source)
                contract_problems = njob.validate()
                if contract_problems:
                    metrics.reject(NORMALIZATION_ERROR, {
                        'title': job_data.get('title'), 'problems': contract_problems,
                    })
                    continue
                metrics.normalized += 1

                # 4. Resolve to ONE canonical company (§11 Company Resolution
                #    Service, apps/jobs/company_resolution.py) instead of the
                #    inline get_or_create that used to live here. Behavior is
                #    preserved (slug-stripping heuristic, name backfill) but
                #    now also persists a (platform, tenant_slug) -> Company
                #    identity so tasks.py's production path and this manual
                #    path resolve the SAME employer to the SAME Company, and
                #    a future ATS migration for this employer is recognized
                #    instead of spawning a duplicate Company row.
                resolution = company_resolver.resolve(
                    platform=njob.ats_provider,
                    tenant_slug=njob.company_slug,
                    company_name=njob.company_name,
                    company_domain=njob.company_domain,
                    fallback_name=source.name,
                    source=source,
                )
                company = resolution.company
                
                # 5. Generate job hash
                job_hash = generate_job_hash({
                    'company': company.name,
                    'title': job_data.get('title', ''),
                    'location': job_data.get('location', ''),
                })
                
                # 6. Layered deduplication (Section 9).
                #    L1: exact (ats_platform, ats_job_id) — strongest identity.
                #    L2: cross-source normalized (company + normalized title + location)
                #        catches the same role posted via a different source/id.
                verdict = dedup_verdict({
                    'ats_platform': job_data.get('ats_platform', ''),
                    'ats_job_id': job_data.get('ats_job_id', ''),
                    'direct_apply_url': apply_url,
                    'company': company.name,
                    'title': job_data.get('title', ''),
                    'location': job_data.get('location', ''),
                })

                existing = None
                if job_data.get('ats_job_id') and job_data.get('ats_platform'):
                    existing = Job.objects.filter(
                        ats_job_id=job_data.get('ats_job_id', ''),
                        ats_platform=job_data.get('ats_platform', ''),
                    ).first()

                if existing is None:
                    # L2 cross-source check against active jobs at this company.
                    norm_title = normalize_title_for_dedup(job_data.get('title', ''))
                    level = dedup_seniority(job_data.get('title', ''))
                    loc = (job_data.get('location', '') or '').lower().strip()
                    for cand in Job.objects.filter(company=company).only(
                        'id', 'title', 'location', 'is_expired', 'quality_state',
                        'ats_platform', 'ats_job_id', 'created_at', 'field_provenance', 'repost_count',
                    )[:200]:
                        # Same core title, compatible level, same place [spec 14 T1]: a Junior role
                        # is never dropped as a duplicate of the Senior one.
                        if (
                            norm_title  # a title that is only a level word ("Intern") never fuzzy-matches
                            and normalize_title_for_dedup(cand.title) == norm_title
                            and levels_compatible(dedup_seniority(cand.title), level)
                            and (cand.location or '').lower().strip() == loc
                        ):
                            existing = cand
                            break

                if existing:
                    existing.mark_reseen()
                    fill_missing(existing, job_data)
                    # Spec 14 E1: the same role under a new id on the same ATS is a repost; count it once per id.
                    try:
                        existing.record_repost(job_data.get('ats_job_id', ''), job_data.get('ats_platform', ''))
                    except Exception as re_err:
                        logger.warning("repost_count_failed job=%s error=%s", existing.pk, re_err)
                    metrics.updated += 1
                    metrics.duplicates += 1
                    metrics.reject(DUPLICATE, job_data.get('title'))
                    continue
                
                # 7. Create new job
                slug = generate_job_slug(
                    company.name,
                    job_data.get('title', ''),
                    job_data.get('ats_job_id', '')
                )

                seniority, seniority_conf = normalize_seniority(
                    job_data.get('title', ''), job_data.get('experience_level', '')
                )
                normalized_loc = normalize_location(job_data.get('location', ''))
                provenance = build_provenance(
                    {**job_data, 'direct_apply_url': apply_url,
                     'location': normalized_loc,
                     'experience_level': seniority or job_data.get('experience_level')},
                    source=job_data.get('ats_platform') or public_slug(source.slug),
                    method='ats_api',
                    confidence=1.0,
                )
                if seniority:
                    provenance['experience_level'] = {
                        'value': seniority, 'source': 'title_inference',
                        'method': 'heuristic', 'confidence': round(seniority_conf, 3),
                    }
                # Record the source-trust dimension separately from content
                # quality so the split is auditable on the persisted job (§6).
                provenance['_source_trust'] = {
                    'value': assessment['source_trust'],
                    'evidence': assessment['source_evidence'],
                    'is_structured_ats': assessment['is_structured_ats'],
                }

                # experience_level must be one of Job.EXPERIENCE_LEVEL_CHOICES
                # (entry/mid/senior/lead). normalize_seniority may return
                # director/executive/student — clamp those to the nearest valid.
                _EXP_CLAMP = {
                    'director': 'lead', 'executive': 'lead', 'c_level': 'lead',
                    'student': 'entry', 'junior': 'entry',
                }
                exp_level = seniority or normalize_experience_level(job_data.get('experience_level')) or 'mid'
                exp_level = _EXP_CLAMP.get(exp_level, exp_level)
                if exp_level not in {'entry', 'mid', 'senior', 'lead'}:
                    exp_level = 'mid'

                # location_type + industry are REQUIRED on Job. The orchestrator
                # previously omitted them (causing create to fail). Derive sane,
                # valid defaults from available signals.
                work_arr = infer_work_arrangement(
                    job_data.get('remote_type'), job_data.get('title', ''), job_data.get('location', '')) or 'onsite'
                loc_type = work_arr if work_arr in {'remote', 'hybrid', 'onsite'} else 'onsite'
                industry = (getattr(company, 'industry', '') or 'technology')

                # Directive-mandated: never invent a currency the source
                # didn't actually give us. resolve_salary_currency returns
                # (None, "") when nothing was supplied — Job.salary_currency
                # then correctly stays NULL (unconfirmed) instead of a
                # fabricated "USD" default.
                _resolved_currency, _raw_currency = resolve_salary_currency(
                    job_data.get('salary_currency')
                )

                try:
                    job = Job.objects.create(
                        company=company,
                        source=source,
                        title=job_data.get('title', ''),
                        slug=slug,
                        description=to_plain(job_data.get('description', '')),
                        location=normalized_loc or 'Not specified',
                        location_type=loc_type,
                        industry=industry,
                        direct_apply_url=apply_url,
                        # source_url is a REQUIRED URLField; it was previously
                        # never set (stored empty). Use the contract's resolved
                        # canonical/source url, falling back to the apply url.
                        source_url=(njob.canonical_job_url or njob.source_url or apply_url),
                        source_type='scraped',
                        employment_type=normalize_employment_type(job_data.get('employment_type')) or 'full_time',
                        experience_level=exp_level,
                        work_arrangement=work_arr,
                        salary_min=job_data.get('salary_min'),
                        salary_max=job_data.get('salary_max'),
                        salary_currency=_resolved_currency,
                        salary_currency_raw=_raw_currency,
                        posted_at=timezone.now().date(),
                        scraped_at=timezone.now(),
                        expires_at=timezone.now() + timedelta(days=90),
                        legitimacy_score=legitimacy_score,
                        legitimacy_flags=legitimacy_flags,
                        ats_platform=job_data.get('ats_platform', ''),
                        ats_job_id=job_data.get('ats_job_id', ''),
                        raw_data=job_data.get('raw_data', {}),
                        field_provenance=provenance,
                    )
                except Exception as ce:
                    # Capture the REAL persistence error instead of hiding it.
                    metrics.reject(PERSISTENCE_ERROR, f"{type(ce).__name__}: {ce}")
                    logger.error("job_persistence_failed", extra={"error": str(ce), "error_type": type(ce).__name__, "title": job_data.get('title')})
                    continue

                added_count += 1
                metrics.created += 1
                store_job_skills(job)  # matching, picks and the plan read these

                # 8. Run verification. A created+verified job is PUBLISHABLE
                #    (visible to users); a created-but-unverified job still
                #    persists but is not counted publishable.
                job_verified = False
                try:
                    verification_engine.verify_job(job)
                    verified_count += 1
                    metrics.verified += 1
                    job_verified = True
                except Exception as ve:
                    metrics.reject(VERIFICATION_ERROR, str(ve))
                    logger.error(f"Verification failed for job {job.id}: {ve}")

                if job_verified:
                    metrics.publishable += 1

                # 8b. Near-duplicate detection (MinHash/LSH) after exact
                #     matching; flag-gated, never deletes rows.
                try:
                    from .pipeline.deduplicator import mark_near_duplicates
                    metrics.duplicates += len(mark_near_duplicates(job))
                except Exception as de:
                    logger.warning("near_dup_failed job=%s error=%s", job.id, de)

                # 9. Search index sync — measure that persisted jobs actually
                #    reach the search backend (§20). Counted separately so a
                #    Typesense outage shows as indexed<created, not silent loss.
                #    sync_job() now returns a real success boolean (it used to
                #    swallow its own exceptions and return None, which made
                #    this always increment even when Typesense 401'd) - only
                #    count indexed when actually confirmed indexed.
                try:
                    from apps.search.service import SearchService
                    if SearchService().sync_job(job):
                        metrics.indexed += 1
                    else:
                        logger.warning("search_sync_not_indexed job=%s", job.id)
                except Exception as se:
                    logger.warning("search_sync_failed job=%s error=%s", job.id, se)

            except Exception as e:
                metrics.errors += 1
                metrics.reject('UNKNOWN', f"{type(e).__name__}: {e}")
                logger.error(f"Failed to process job: {e}")
                continue

        # Emit aggregated run metrics + zero-yield anomaly alert (§21).
        # NOTE: this module uses stdlib logging, which does NOT accept arbitrary
        # kwargs — pass the summary as a single formatted arg. Set the attribute
        # FIRST so metrics are always retrievable even if logging misbehaves.
        summary = metrics.to_dict()
        summary['degraded'] = metrics.is_degraded
        summary['zero_yield_anomaly'] = metrics.is_zero_yield_anomaly
        self._last_run_metrics = summary

        # §5/§10/§8: persist this run (incl. Direct-Apply resolution metrics)
        # so "which source produces the most VERIFIED DIRECT APPLY jobs" is a
        # real query, not a log grep. A persistence failure here must never
        # break the actual scraping run that already succeeded.
        try:
            from .models import ScraperRun
            from .strategy_router import decide_route
            tier_name = ""
            try:
                tier_name = decide_route(source).tier.name
            except Exception:
                logger.warning("orchestrator._process_jobs: suppressed error", exc_info=True)
            run_row = ScraperRun.record(source, summary, strategy_tier=tier_name,
                                        started_at=run_started_at, finished_at=timezone.now())
            from .ops import check_anomalies
            check_anomalies(source, run_row)
        except Exception as rec_err:
            logger.warning("scraper_run_persist_failed: %s", rec_err)

        try:
            if metrics.is_zero_yield_anomaly:
                logger.warning("scrape_zero_yield_anomaly: %s", summary)
            elif metrics.is_degraded:
                logger.warning("scrape_run_degraded: %s", summary)
            else:
                logger.info("scrape_run_metrics: %s", summary)
        except Exception:
            logger.warning("orchestrator._process_jobs: suppressed error", exc_info=True)

        return added_count

    def scrape_all_sources(self) -> Dict:
        """
        Scrape all active sources synchronously.

        Returns:
            Dict with total_found and total_added counts.
        """
        total_found = 0
        total_added = 0

        sources = Source.objects.filter(is_active=True)

        for source in sources:
            if not self.should_scrape_source(source):
                continue

            try:
                source.last_run_at = timezone.now()
                source.save(update_fields=['last_run_at'])

                jobs, added = self.scrape_source(source)
                total_found += len(jobs)
                total_added += added
            except Exception as e:
                logger.error(f"Failed to scrape source {source.id}: {e}")
                continue

        return {
            'total_found': total_found,
            'total_added': total_added,
        }


# Global orchestrator instance
orchestrator = ScraperOrchestrator()


@shared_task(bind=True, max_retries=3)
def scrape_all_sources_orchestrated(self):
    """
    Master scraping task with orchestrator features.
    """
    from apps.core.flags import is_enabled

    if not is_enabled("scraping"):
        return {"skipped": "feature_disabled"}
    start_time = timezone.now()
    total_found = 0
    total_added = 0
    
    try:
        # Get all active sources
        sources = Source.objects.filter(is_active=True)
        
        for source in sources:
            try:
                # Check if should scrape based on schedule
                if not orchestrator.should_scrape_source(source):
                    continue
                
                # Update source status
                source.last_run_at = timezone.now()
                source.last_run_status = 'running'
                source.save(update_fields=['last_run_at', 'last_run_status'])
                
                # Scrape with orchestrator
                jobs, added = orchestrator.scrape_source(source)
                
                # Update source stats
                source.jobs_found_last_run = len(jobs)
                source.jobs_added_last_run = added
                source.last_run_status = 'success'
                source.error_count = 0
                source.last_error = ''

                # §9: fold this run's health into the source lifecycle so a
                # rotting source (fetching but never persisting) auto-flags as
                # DEGRADED and accrues zero-yield runs that trigger rediscovery.
                run = getattr(orchestrator, '_last_run_metrics', None) or {}
                if run.get('degraded'):
                    source.consecutive_zero_yield_runs = (
                        (source.consecutive_zero_yield_runs or 0) + 1
                    )
                    # Don't clobber a terminal state (migrated/invalid/disabled).
                    if source.lifecycle_state in ('active', 'degraded'):
                        source.lifecycle_state = 'degraded'
                else:
                    source.consecutive_zero_yield_runs = 0
                    if source.lifecycle_state == 'degraded':
                        source.lifecycle_state = 'active'
                source.save()
                
                total_found += len(jobs)
                total_added += added
                
            except Exception as e:
                # Log error and continue
                source.last_run_status = 'failed'
                source.error_count += 1
                source.last_error = str(e)
                source.save()
                continue
        
        # Update pipeline health
        duration = (timezone.now() - start_time).total_seconds()
        pipeline_health, created = PipelineHealth.objects.get_or_create(
            task_name='scrape_all_sources_orchestrated',
            defaults={
                'last_run_at': start_time,
                'last_status': 'success',
                'last_duration': duration,
                'run_count': 1,
            }
        )
        if not created:
            pipeline_health.last_run_at = start_time
            pipeline_health.last_status = 'success'
            pipeline_health.last_duration = duration
            pipeline_health.run_count += 1
            pipeline_health.save()
        
        return {
            'status': 'success',
            'total_found': total_found,
            'total_added': total_added,
            'duration': duration,
        }
        
    except Exception as exc:
        PipelineHealth.objects.update_or_create(
            task_name='scrape_all_sources_orchestrated',
            defaults={
                'last_run_at': start_time,
                'last_status': 'failed',
                'last_error': str(exc),
            }
        )
        raise self.retry(exc=exc, countdown=60 * 10)


def scrape_single_source_orchestrated(source_id: str) -> Dict:
    """
    Scrape a single source using orchestrator.
    
    Args:
        source_id: Source ID
        
    Returns:
        Dict with scrape results
    """
    from apps.core.flags import is_enabled

    if not is_enabled("scraping"):
        return {"skipped": "feature_disabled"}
    try:
        source = Source.objects.get(id=source_id)
    except Source.DoesNotExist:
        return {'error': f'Source {source_id} not found'}
    
    jobs, added = orchestrator.scrape_source(source)
    
    return {
        'source': source.name,
        'found': len(jobs),
        'added': added,
    }
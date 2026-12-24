"""
Celery tasks for job scraping pipeline.
"""
from celery import shared_task
from apps.core.task_locks import single_instance
from django.utils import timezone
from datetime import timedelta
from typing import List, Dict

from apps.jobs.models import Job, Source, Company
from apps.jobs.company_resolution import company_resolver
from apps.core.models import PipelineHealth, PlatformConfig

from .ats import (
    greenhouse, lever, ashby, bamboohr, smartrecruiters, workable, teamtailor,
    workday, icims, oracle, sap, eightfold, recruitee, personio, jobvite,
    breezy, pinpoint, rippling, freshteam, manatal, join, gem, polymer, comeet, jobscore,
)
from .orchestrator import orchestrator, scrape_all_sources_orchestrated
from .strategy_router import StrategyRouter
from . import ops, run_limits
from .pipeline.url_resolver import is_direct_company_url, verify_url_live
from .pipeline.legitimacy import calculate_legitimacy_score
from .pipeline.deduplicator import generate_job_hash, generate_job_slug
from .source_secret import base_slug, public_slug
from .pipeline.normalizer import (
    normalize_employment_type,
    normalize_seniority,
    infer_work_arrangement,
    normalize_location,
    build_provenance,
    resolve_salary_currency,
)

# Import verification engine
from .pipeline.enrich import fill_missing
from .pipeline.text import to_plain
from apps.skills.job_skills import store as store_job_skills
from apps.verification.engine import VerificationEngine
from apps.verification.stages import ATSFingerprintStage


def _execute_source(source: Source, started_at, window=None):
    """Run one source and record the result on it. Returns (found, added), or None when the run failed.
    Shared by the 6-hourly sweep, the per-source dispatcher and run-now, so all three leave the same trail
    (last_run_at, last_run_status, error_count, run history, failure alert)."""
    from apps.core.flags import is_enabled

    try:
        # Update source status
        source.last_run_at = timezone.now()
        source.last_run_status = 'running'
        source.save(update_fields=['last_run_at', 'last_run_status'])

        # Scrape based on ATS platform
        run_limits.enforce_rate(source)  # M13.2b: only when the source has its own rate limit
        with run_limits.page_limit(source):
            jobs = scrape_source(source)
        jobs, _dropped = run_limits.apply_filters(jobs, source)  # category, location, language filters
        if window is not None:  # M13.2d: a backfill keeps only jobs posted inside its date range
            jobs = run_limits.apply_window(jobs, window)
        jobs = _apply_quota(jobs, source)

        # Process and store jobs
        added = process_and_store_jobs(jobs, source)
        ops.record_run(source, found=len(jobs), added=added, started_at=started_at)

        # Update source stats
        now = timezone.now()
        source.jobs_found_last_run = len(jobs)
        source.jobs_added_last_run = added
        source.last_run_status = 'success'
        source.error_count = 0
        source.last_error = ''
        source.last_success_at = now
        if len(jobs) > 0:
            source.last_nonzero_at = now
        # §4/§11 anomaly-detection input: exponential moving average
        # (alpha=0.3) of jobs found per run, so "historical average
        # 700, this run 0" can be measured against a real trailing
        # average instead of a hardcoded threshold. EMA chosen over a
        # simple running mean so it adapts to a source's genuinely
        # growing/shrinking posting volume rather than being anchored
        # to its very first runs forever.
        prev_avg = source.historical_average_jobs or 0.0
        source.historical_average_jobs = (
            len(jobs) if prev_avg == 0.0 else (0.3 * len(jobs) + 0.7 * prev_avg)
        )
        source.save()

        return len(jobs), added
    except Exception as e:
        # Log error and continue with next source
        source.last_run_status = 'failed'
        source.error_count += 1
        source.last_error = str(e)
        source.last_failure_at = timezone.now()
        source.save()
        ops.record_failure(source, e)
        if is_enabled("scraper_auto_pause", default=False):
            # A failed run needs a history row so "3 failed runs in a row" can be seen.
            ops.record_run(source, found=0, added=0, started_at=started_at, error=str(e))
        from apps.core.admin_notifications import raise_notification
    
        raise_notification(
            category="scraping", severity="high" if source.error_count >= 3 else "warning",
            title=f"Source failed: {source.name}"[:200], body=str(e)[:500],
            dedupe_key=f"source:{source.pk}:failed", entity_ref=f"source:{source.pk}",
        )
        return None


@shared_task(bind=True, max_retries=3)
@single_instance("scraper.scrape_all", ttl=21600)
def scrape_all_sources(self):
    """
    Master scraping task - runs all active sources.
    Called by Celery Beat every 6 hours.
    """
    from apps.core.flags import is_enabled

    if not is_enabled("scraping"):
        import logging

        logging.getLogger(__name__).warning("scrape_all_sources skipped: feature 'scraping' is switched off")
        return {"skipped": "feature_disabled"}
    start_time = timezone.now()
    total_found = 0
    total_added = 0
    
    try:
        # Get all active sources
        sources = Source.objects.filter(is_active=True)
        
        per_source_schedule = is_enabled("scraper_control_center", default=False)
        for source in sources:
            if not is_enabled("scraping"):
                break  # stop-all pressed while this sweep was running: no new source starts, running ones finish
            # 03-scraping task 2: with the control center on, each source follows its own schedule.
            if per_source_schedule:
                source.refresh_from_db(fields=["last_run_at", "is_active", "archived_at"])
                if not source.is_active or source.archived_at or not orchestrator.should_scrape_source(source):
                    continue
            result = _execute_source(source, start_time)
            if result is not None:
                total_found += result[0]
                total_added += result[1]

        # Update pipeline health
        duration = (timezone.now() - start_time).total_seconds()
        pipeline_health, created = PipelineHealth.objects.get_or_create(
            task_name='scrape_all_sources',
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
        # Update pipeline health with failure
        PipelineHealth.objects.update_or_create(
            task_name='scrape_all_sources',
            defaults={
                'last_run_at': start_time,
                'last_status': 'failed',
                'last_error': str(exc),
            }
        )
        raise self.retry(exc=exc, countdown=60 * 10)  # Retry in 10 minutes


def _apply_quota(jobs: List[Dict], source: Source) -> List[Dict]:
    """Trim a fetched list to what the source's per-run, daily, weekly and global caps still allow."""
    try:
        cap = ops.run_cap(source)
    except Exception:
        return jobs
    return jobs if cap is None else jobs[:cap]


def _dispatch_structured_ats(platform: str, company_slug: str) -> List[Dict]:
    """TIER 0 (STRUCTURED) connector dispatch.

    This is the ORIGINAL scrape_source if/elif body, unchanged, now extracted
    into its own function so StrategyRouter can call it as `structured_runner`
    without any duplicated logic. Keep this in sync with
    ScraperOrchestrator.scrape_source in orchestrator.py (same dispatch set).
    """
    if platform == 'greenhouse':
        return greenhouse.fetch_greenhouse_jobs(company_slug)
    elif platform == 'lever':
        return lever.fetch_lever_jobs(company_slug)
    elif platform == 'ashby':
        return ashby.fetch_ashby_jobs(company_slug)
    elif platform == 'bamboohr':
        return bamboohr.fetch_bamboohr_jobs(company_slug)
    elif platform == 'smartrecruiters':
        return smartrecruiters.fetch_smartrecruiters_jobs(company_slug)
    elif platform == 'workable':
        return workable.fetch_workable_jobs(company_slug)
    elif platform == 'teamtailor':
        return teamtailor.fetch_teamtailor_jobs(company_slug)
    elif platform == 'workday':
        return workday.fetch_workday_jobs(company_slug)
    elif platform == 'icims':
        return icims.fetch_icims_jobs(company_slug)
    elif platform == 'eightfold':
        return eightfold.fetch_eightfold_jobs(company_slug)
    elif platform == 'recruitee':
        return recruitee.fetch_recruitee_jobs(company_slug)
    elif platform == 'personio':
        return personio.fetch_personio_jobs(company_slug)
    elif platform == 'oracle':
        return oracle.fetch_oracle_jobs(company_slug)
    elif platform == 'sap':
        return sap.fetch_sap_jobs(company_slug)
    elif platform == 'jobvite':
        return jobvite.fetch_jobvite_jobs(company_slug)
    elif platform == 'breezy':
        return breezy.fetch_breezy_jobs(company_slug)
    elif platform == 'pinpoint':
        return pinpoint.fetch_pinpoint_jobs(company_slug)
    elif platform == 'rippling':
        return rippling.fetch_rippling_jobs(company_slug)
    elif platform == 'freshteam':
        return freshteam.fetch_freshteam_jobs(company_slug)
    elif platform == 'manatal':
        return manatal.fetch_manatal_jobs(company_slug)
    elif platform == 'gem':
        return gem.fetch_gem_jobs(company_slug)
    elif platform == 'polymer':
        return polymer.fetch_polymer_jobs(company_slug)
    elif platform == 'comeet':
        return comeet.fetch_comeet_jobs(company_slug)
    elif platform == 'jobscore':
        return jobscore.fetch_jobscore_jobs(company_slug)
    elif platform == 'join':
        return join.fetch_join_jobs(company_slug)
    else:
        # A configured Source routed here with an unknown platform string.
        # StrategyRouter only calls this for Tier.STRUCTURED decisions, i.e.
        # platform IS in STRATEGY_ROUTER's STRUCTURED_ATS set, so reaching
        # this branch means STRUCTURED_ATS and this dispatch have drifted out
        # of sync - log loudly so that drift is visible instead of silent.
        import structlog
        structlog.get_logger().warning(
            "scrape_source_structured_dispatch_gap", platform=platform
        )
        return []


def _fetch_careers_page(source: Source):
    """Fetch the careers page HTML for the JSON-LD step (SSRF-guarded)."""
    from apps.core.safe_fetch import safe_fetch
    from . import compliance, politeness

    url = source.url
    # robots.txt: a stored "disallowed" always stops the fetch; with compliance required it must be a pass.
    if source.robots_allowed is False or (compliance.compliance_required() and source.robots_allowed is not True):
        raise ValueError("robots.txt does not allow this careers url")
    politeness.wait_for_url_host(url)
    res = safe_fetch(url, method="GET", allow_http=True, read_body=True, max_size=5_000_000)  # SSRF check on every hop
    if not res.is_live:
        raise ValueError(f"careers page answered {res.status_code}")
    return res.content.decode("utf-8", errors="replace"), res.final_url


def _adaptive_fallback_runner(source: Source) -> List[Dict]:
    """TIER 3 (ADAPTIVE) fallback for sources with no known structured ATS
    connector.

    Per the Notion lesson (§8-10): never guess a page-specific scraper for an
    "unknown" source before checking whether it is actually a KNOWN ATS we
    just haven't recorded (employer migrated, or the seed data is stale). So
    this always runs source discovery FIRST and only drops to the real
    out-of-process Scrapling adaptive extractor if discovery finds nothing.
    """
    import os
    import structlog
    from django.conf import settings

    log = structlog.get_logger()
    company_slug = public_slug(base_slug(source))

    # Step 1: source discovery — probe known ATS endpoint templates before
    # ever paying for the heavier adaptive/out-of-process tier.
    try:
        from .strategy_router import STRUCTURED_ATS
        from .pipeline.source_discovery import discover_ats, safe_json_fetcher

        _fetcher = safe_json_fetcher  # SSRF-guarded, rate-limited, honest User-Agent

        discovery = discover_ats(company_slug, fetcher=_fetcher)
        if discovery.healthy and discovery.provider in STRUCTURED_ATS:
            log.info(
                "adaptive_fallback_discovered_known_ats",
                source=public_slug(source.slug), provider=discovery.provider,
                job_count=discovery.job_count,
            )
            jobs = _dispatch_structured_ats(discovery.provider, discovery.tenant or company_slug)
            if jobs:
                return jobs
    except Exception as e:
        log.warning("adaptive_fallback_discovery_failed", source=public_slug(source.slug), error=str(e))

    # Step 2: real Tier-3 adaptive extraction via the isolated Scrapling
    # out-of-process runner. Inert (returns []) unless SCRAPLING_RUNNER_PYTHON
    # is configured — Scrapling is never installed into this venv.
    if not getattr(source, 'adaptive_allowed', True):
        log.info("adaptive_fallback_disabled_for_source", source=public_slug(source.slug))
        return []

    url = getattr(source, 'url', '') or ''
    if not url:
        return []

    # Two equally-valid ways to configure the isolated runner (§5 of the
    # Dockerfile docstring): a full command list (e.g. the reproducible
    # Docker image) takes priority over a bare python-executable path.
    runner_cmd_list = list(getattr(settings, 'SCRAPLING_RUNNER_CMD', []) or [])
    runner_python = getattr(settings, 'SCRAPLING_RUNNER_PYTHON', '') or os.environ.get('SCRAPLING_RUNNER_PYTHON', '')

    if runner_cmd_list:
        runner_cmd = runner_cmd_list
    elif runner_python:
        runner_script = os.path.normpath(os.path.join(
            os.path.dirname(__file__), "extraction_runners", "scrapling_runner.py",
        ))
        runner_cmd = [runner_python, runner_script]
    else:
        log.info("adaptive_fallback_no_runner_configured", source=public_slug(source.slug))
        return []

    try:
        from .pipeline.extraction_adapter import OutOfProcessBackend, ExtractionTier

        backend = OutOfProcessBackend(
            name="scrapling", tier=ExtractionTier.ADAPTIVE_PARSER,
            runner_cmd=runner_cmd,
        )
        if not backend.available():
            return []
        result = backend.extract(url)
        if not result.ok:
            log.info("adaptive_fallback_no_jobs", source=public_slug(source.slug), error=result.error)
        return result.jobs or []
    except Exception as e:
        log.warning("adaptive_fallback_runner_failed", source=public_slug(source.slug), error=str(e))
        return []


def scrape_source(source: Source) -> List[Dict]:
    """
    Scrape jobs from a single source.

    Routes through StrategyRouter (apps.scraper.strategy_router) so the tiered
    acquisition strategy is the REAL dispatch path, not a parallel/inert one.
    structured_runner wraps the exact pre-existing if/elif dispatch (zero
    behavior change for any source with a known ats_platform); adaptive_runner
    is the new Tier-3 fallback (source discovery -> Scrapling out-of-process),
    only reached for sources whose platform is NOT in STRUCTURED_ATS.
    """
    router = StrategyRouter(
        structured_runner=_dispatch_structured_ats,
        adaptive_runner=_adaptive_fallback_runner,
        page_fetcher=_fetch_careers_page,
    )
    jobs, _decision = router.run(source)
    return jobs


def process_and_store_jobs(jobs: List[Dict], source: Source) -> int:
    """
    Process scraped jobs and store valid ones to database.
    Returns count of jobs added.
    """
    added_count = 0
    blocked_count = 0
    verified_count = 0
    
    # Initialize verification engine
    verification_engine = VerificationEngine()
    ats_stage = ATSFingerprintStage()
    
    for job_data in jobs:
        try:
            # 1. Validate apply URL
            apply_url = job_data.get('direct_apply_url') or job_data.get('apply_url')
            
            if not apply_url or not is_direct_company_url(apply_url):
                # Skip jobs without direct apply URLs
                continue
            
            # 2. Check ATS fingerprint - block blocked aggregators
            ats_result = ats_stage.run(apply_url)
            if ats_result.platform == "BLOCKED_AGGREGATOR":
                blocked_count += 1
                continue
            
            # 3. Calculate legitimacy score
            legitimacy_score, legitimacy_flags = calculate_legitimacy_score(job_data)
            
            # Skip obviously scam jobs
            if legitimacy_score < 0.4:
                continue
            
            # 4. Resolve to ONE canonical company (§11 Company Resolution
            #    Service) instead of the old inline get_or_create, which
            #    stored the raw lowercase board slug as the company's NAME
            #    (e.g. a company literally named "stripe"). The resolver also
            #    persists a (platform, tenant_slug) -> Company identity so a
            #    future ATS migration for this same employer (see
            #    source_discovery.py's Notion/Plaid/Ramp lesson) reuses this
            #    Company instead of creating a duplicate.
            platform = job_data.get('ats_platform', '') or (source.ats_platform or '')
            tenant_slug = job_data.get('company_slug', '') or public_slug(source.slug)
            resolution = company_resolver.resolve(
                platform=platform,
                tenant_slug=tenant_slug,
                company_domain=job_data.get('company_domain', ''),
                fallback_name=source.name,
                source=source,
            )
            company = resolution.company
            
            # 5. Generate job hash for deduplication
            job_hash = generate_job_hash({
                'company': company.name,
                'title': job_data.get('title', ''),
                'location': job_data.get('location', ''),
            })
            
            # 6. Check if job already exists
            existing = Job.objects.filter(
                ats_job_id=job_data.get('ats_job_id', ''),
                ats_platform=job_data.get('ats_platform', ''),
            ).first()
            
            if existing:
                existing.mark_reseen()
                fill_missing(existing, job_data)
                continue
            
            # 7. Create new job
            slug = generate_job_slug(
                company.name,
                job_data.get('title', ''),
                job_data.get('ats_job_id', '')
            )
            
            from datetime import date

            # location_type + industry are REQUIRED on Job; clamp experience_level
            # to valid choices (entry/mid/senior/lead). Previously omitted →
            # every create raised and was swallowed (fetched N / added 0).
            _exp = normalize_seniority(job_data.get('title', ''), job_data.get('experience_level', ''))[0] or 'mid'
            _exp = {'director': 'lead', 'executive': 'lead', 'c_level': 'lead',
                    'student': 'entry', 'junior': 'entry'}.get(_exp, _exp)
            if _exp not in {'entry', 'mid', 'senior', 'lead'}:
                _exp = 'mid'
            _work_arr = infer_work_arrangement(
                job_data.get('remote_type'), job_data.get('title', ''), job_data.get('location', '')) or 'onsite'
            _loc_type = _work_arr if _work_arr in {'remote', 'hybrid', 'onsite'} else 'onsite'
            _industry = getattr(company, 'industry', '') or 'technology'
            # Never invent a currency the source didn't actually supply.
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
                    location=normalize_location(job_data.get('location', '')) or 'Not specified',
                    location_type=_loc_type,
                    industry=_industry,
                    direct_apply_url=apply_url,
                    source_type='scraped',
                    employment_type=normalize_employment_type(job_data.get('employment_type')) or 'full_time',
                    experience_level=_exp,
                    work_arrangement=_work_arr,
                    salary_min=job_data.get('salary_min'),
                    salary_max=job_data.get('salary_max'),
                    salary_currency=_resolved_currency,
                    salary_currency_raw=_raw_currency,
                    posted_at=date.today(),
                    scraped_at=timezone.now(),
                    expires_at=timezone.now() + timedelta(days=90),
                    legitimacy_score=legitimacy_score,
                    legitimacy_flags=legitimacy_flags,
                    ats_platform=job_data.get('ats_platform', ''),
                    ats_job_id=job_data.get('ats_job_id', ''),
                    raw_data=job_data.get('raw_data', {}),
                    field_provenance=build_provenance(
                        job_data,
                        source=job_data.get('ats_platform') or public_slug(source.slug),
                        method='ats_api',
                        confidence=1.0,
                    ),
                )
            except Exception as ce:
                import structlog
                structlog.get_logger().error(
                    "job_persistence_failed", error=str(ce),
                    error_type=type(ce).__name__, title=job_data.get('title'),
                    source=public_slug(source.slug),
                )
                continue

            store_job_skills(job)  # matching, picks and the plan read these

            # 8. Run full verification on new job
            try:
                verification_result = verification_engine.verify_job(job)
                verified_count += 1
            except Exception as ve:
                # Log verification error but don't block the job
                print(f"Verification failed for job {job.id}: {ve}")
            
            added_count += 1
            
        except Exception as e:
            # Log error and continue
            print(f"Failed to process job: {e}")
            continue
    
    return added_count


@shared_task
@single_instance("scraper.enrich_empty_jobs", ttl=3000)
def enrich_empty_jobs(limit: int = 200) -> dict:
    """Fetch the text of visible jobs that were saved without it (one polite request per job)."""
    from .pipeline.enrich import enrich_empty_jobs as run

    return run(limit)


@shared_task
@single_instance("scraper.verify_apply_urls", ttl=14400)
def verify_apply_urls():
    """
    Daily task - checks every active job's apply URL using verification engine.
    Marks jobs as expired if URL is dead.
    """
    from apps.verification.engine import VerificationEngine
    
    start_time = timezone.now()
    checked = 0
    expired = 0
    
    try:
        # Get all active jobs
        jobs = Job.objects.filter(is_expired=False)
        
        verification_engine = VerificationEngine()
        
        for job in jobs.iterator():
            try:
                # Run verification to check URL liveness
                result = verification_engine.verify_job(job)
                
                url_dead = not result.url_accessible
                if result.status == "expired" or url_dead:
                    job.is_expired = True
                    job.quality_state = 'expired'
                    expired += 1

                checked += 1
            except Exception as ve:
                print(f"Verification failed for job {job.id}: {ve}")
                continue

            job.save(update_fields=['is_expired', 'quality_state'])

            if url_dead and job.source_type == 'employer_posted':
                # F10: tell the employer users of this company, after the save,
                # and never let a queue error stop the check.
                try:
                    from apps.emails.tasks import send_dead_url_notification

                    send_dead_url_notification.delay(job.id, job.direct_apply_url or job.source_url)
                except Exception as qe:
                    print(f"Dead-URL e-mail not queued for job {job.id}: {qe}")
        
        if expired:
            from apps.core.admin_notifications import raise_notification

            raise_notification(
                category="apply_links", severity="high" if expired >= 50 else "warning",
                title=f"{expired} apply links found dead in the daily check",
                dedupe_key=f"apply_links:{timezone.now().date().isoformat()}",
            )

        # Update pipeline health
        duration = (timezone.now() - start_time).total_seconds()
        pipeline_health, created = PipelineHealth.objects.get_or_create(
            task_name='verify_apply_urls',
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
            'checked': checked,
            'expired': expired,
        }
        
    except Exception as e:
        PipelineHealth.objects.update_or_create(
            task_name='verify_apply_urls',
            defaults={
                'last_run_at': start_time,
                'last_status': 'failed',
                'last_error': str(e),
            }
        )
        raise


@shared_task
def verify_employer_posted_job(job_id: int):
    """
    Verify employer-posted jobs. Auto-verifies if employer is verified.
    """
    from apps.verification.engine import VerificationEngine
    
    try:
        job = Job.objects.get(id=job_id)
        verification_engine = VerificationEngine()
        result = verification_engine.verify_employer_posted_job(job)
        return {
            'status': result.status,
            'trust_score': result.trust_score,
        }
    except Job.DoesNotExist:
        return {'error': 'Job not found'}


@shared_task
@single_instance("scraper.expire_old_jobs", ttl=3600)
def expire_old_jobs():
    """
    Daily task - marks jobs older than max_job_age_days as expired.
    """
    try:
        config = PlatformConfig.objects.get(pk=1)
        cutoff_date = timezone.now() - timedelta(days=config.max_job_age_days)
    except PlatformConfig.DoesNotExist:
        cutoff_date = timezone.now() - timedelta(days=90)
    
    expired_count = Job.objects.filter(
        created_at__lt=cutoff_date,
        is_expired=False
    ).update(is_expired=True, quality_state='expired')
    
    return {'expired': expired_count}


JOB_QUALITY_FLAG = "job_quality_sweep"


@shared_task
def sweep_stale_jobs():
    """Daily job-quality run (see apps.scraper.job_quality for the ladder and caps). Name kept for the beat row.
    No-op unless the switch `job_quality_sweep` is on; one run at a time; every step is batch-capped."""
    from .job_quality import run_sweep

    return run_sweep()


@shared_task(bind=True, max_retries=12)  # a held lock is retried every 5 minutes for an hour (the lock TTL)
@single_instance("scraper.scrape_source", ttl=3600, key=lambda self, source_id, *a, **k: source_id, retry_in=300)
def scrape_single_source(self, source_id: str, backfill_from: str = "", backfill_to: str = ""):
    """
    Scrape a single source by ID.
    Useful for manual testing or on-demand scraping. With backfill_from / backfill_to (ISO dates, at most
    run_limits.MAX_BACKFILL_DAYS apart) only jobs posted inside that range are kept (M13.2d).
    """
    from apps.core.flags import is_enabled

    if not is_enabled("scraping"):
        return {"skipped": "feature_disabled"}
    try:
        source = Source.objects.get(id=source_id)
    except Source.DoesNotExist:
        return {'error': f'Source {source_id} not found'}
    
    window = None
    if backfill_from or backfill_to:
        from datetime import date

        try:
            window = run_limits.parse_window(date.fromisoformat(backfill_from), date.fromisoformat(backfill_to))
        except ValueError as exc:
            return {'error': f'bad backfill range: {exc}'}
    result = _execute_source(source, timezone.now(), window=window)
    if result is None:
        return {'source': source.name, 'error': source.last_error[:300]}
    return {
        'source': source.name,
        'found': result[0],
        'added': result[1],
    }


@shared_task
def discover_source_proposals():
    """Weekly: JobSpy (aggregator, discovery only) finds employers; each becomes a source proposal for staff review.
    No-op unless the switch `scraper_discovery` is on. Common Crawl only when SCRAPER_DISCOVERY_COMMON_CRAWL is true."""
    from django.conf import settings

    from .discovery.proposals import run_discovery

    return run_discovery(jobspy=True, common_crawl=bool(getattr(settings, "SCRAPER_DISCOVERY_COMMON_CRAWL", False)))


@shared_task
def dispatch_due_sources():
    """Beat tick (every 5 minutes): queue every source whose own schedule says it is due.

    The schedule (cron or "every 30m") and the pause state are read from the database on each tick, so an
    edit in the console is honored at the next tick with no restart. Stop-all (`scraping` off) means nothing
    new is queued; runs already started finish. A source is claimed with a compare-and-set on `last_run_at`,
    so two ticks (or the 6-hourly sweep) cannot queue it twice. No-op unless `scraper_control_center` is on.
    """
    from apps.core.flags import is_enabled

    if not is_enabled("scraping"):
        return {"skipped": "scraping_stopped"}
    if not is_enabled("scraper_control_center", default=False):
        return {"skipped": "control_center_off"}
    queued = []
    for source in Source.objects.filter(is_active=True, archived_at__isnull=True):
        if not is_enabled("scraping"):
            break  # stop-all pressed mid-tick
        if not orchestrator.should_scrape_source(source):
            continue
        claimed = Source.objects.filter(pk=source.pk, last_run_at=source.last_run_at, is_active=True).update(
            last_run_at=timezone.now(), last_run_status='queued')
        if claimed:
            scrape_single_source.delay(str(source.id))
            queued.append(str(source.uuid))
    return {"queued": queued}


@shared_task
def scrape_single_url(url: str):
    """
    Scrape jobs from a single URL using the adaptive scraper.
    Triggered by changedetection.io when a career page changes.
    """
    from apps.core.flags import is_enabled

    if not is_enabled("scraping"):
        return {"skipped": "feature_disabled"}
    try:
        from apps.intelligence.adaptive_scraper import get_adaptive_scraper

        scraper = get_adaptive_scraper()
        jobs = scraper.scrape_career_page(url)

        if not jobs:
            return {'url': url, 'found': 0, 'added': 0}

        source = Source.objects.filter(url__icontains=url[:100]).first()
        if not source:
            return {'url': url, 'found': len(jobs), 'added': 0, 'note': 'No matching source'}

        added = process_and_store_jobs(jobs, source)
        return {'url': url, 'found': len(jobs), 'added': added}

    except Exception as e:
        return {'url': url, 'error': str(e)}


@shared_task
@single_instance("scraper.career_page_changes", ttl=3600)
def process_career_page_changes():
    """
    Process all detected career page changes from changedetection.io.
    Scheduled to run every hour.
    """
    from .change_detection import get_career_page_monitor

    monitor = get_career_page_monitor()
    if not monitor.is_available:
        return {'status': 'skipped', 'reason': 'changedetection.io not available'}

    result = monitor.process_changes()
    return result


@shared_task
def register_career_pages_for_monitoring():
    """Register all active sources for career page monitoring."""
    from .change_detection import get_career_page_monitor

    monitor = get_career_page_monitor()
    if not monitor.is_available:
        return {'status': 'skipped', 'reason': 'changedetection.io not available'}

    registered = monitor.register_source_pages()
    return {'registered': registered}
import django_filters
from django.db.models import Q
from django.utils import timezone
from datetime import timedelta
from apps.jobs.models import Job

# Countries offered by the jobs list filter (Egypt and the Gulf first). Jobs carry a free-text location, so a
# country matches its English and Arabic names and its main cities. Codes are ISO 3166-1 alpha-2.
COUNTRY_TERMS = {
    "EG": ["egypt", "مصر", "cairo", "القاهرة", "giza", "الجيزة", "alexandria", "الإسكندرية", "new cairo", "6th of october"],
    "SA": ["saudi", "السعودية", "riyadh", "الرياض", "jeddah", "جدة", "dammam", "الدمام", "khobar", "الخبر"],
    "AE": ["united arab emirates", "uae", "الإمارات", "dubai", "دبي", "abu dhabi", "أبوظبي", "sharjah", "الشارقة"],
    "QA": ["qatar", "قطر", "doha", "الدوحة"],
    "KW": ["kuwait", "الكويت"],
    "BH": ["bahrain", "البحرين", "manama", "المنامة"],
    "OM": ["oman", "عُمان", "muscat", "مسقط", "re:عمان(?![^a-zء-ي]{0,4}الأردن)"],  # bare عمان is Oman unless الأردن follows
    "JO": ["jordan", "الأردن", "amman", "عمّان"],
    "MA": ["morocco", "المغرب", "casablanca", "الدار البيضاء", "rabat"],
}


# Cities offered by the city filter (allowlist; any other value is ignored). Same free-text matching as COUNTRY_TERMS.
CITY_TERMS = {
    "cairo": ["cairo", "القاهرة", "new cairo", "القاهرة الجديدة"],
    "giza": ["giza", "الجيزة", "6th of october", "السادس من أكتوبر"],
    "alexandria": ["alexandria", "الإسكندرية", "الاسكندرية"],
    "riyadh": ["riyadh", "الرياض"],
    "jeddah": ["jeddah", "جدة"],
    "dammam": ["dammam", "الدمام", "khobar", "الخبر"],
    "dubai": ["dubai", "دبي"],
    "abu_dhabi": ["abu dhabi", "أبوظبي", "ابوظبي"],
    "doha": ["doha", "الدوحة"],
    "amman": ["amman", "عمّان", "re:عمان[^a-zء-ي]{0,4}الأردن"],
    "casablanca": ["casablanca", "الدار البيضاء"],
}

# Remote jobs count as MENA-eligible only when the stored location text names a MENA country or city, or the region.
# shortcut: no structured "eligible countries" field exists on Job, so this is text matching; upgrade when one is stored.
MENA_REGION_TERMS = ["mena", "middle east", "gcc", "الشرق الأوسط", "الخليج"]


def location_matches(terms):
    """Q matching the location text on whole words only, so "oman" never matches Romania or "mena" Philomena.
    A term starting with "re:" is a raw regex; others are escaped. Letters are Latin a-z and Arabic ء-ي; the same
    pattern runs on Postgres (~*) and on the Python regex used by the SQLite tests, so no \\m \\M.
    shortcut: a regex scan with no index; add a pg_trgm index on location if the list gets slow."""
    import re

    parts = [t[3:] if t.startswith("re:") else re.escape(t) for t in terms]
    return Q(location__iregex=r"(^|[^a-zء-ي])(" + "|".join(parts) + r")($|[^a-zء-ي])")


def country_first(queryset, code):
    """Jobs in this country first, then all the others, each group in the order it already had. Hides nothing."""
    terms = COUNTRY_TERMS.get((code or "").strip().upper())
    if not terms:
        return queryset
    from django.db.models import Case, IntegerField, Value, When

    order = queryset.query.order_by or ("-posted_at",)
    return queryset.annotate(
        _home=Case(When(location_matches(terms), then=Value(0)), default=Value(1), output_field=IntegerField()),
    ).order_by("_home", *order)


def direct_apply_only(queryset):
    """The SQL form of Job.can_apply_direct (the Apply gate): verified employer URL, open, not past its deadline,
    and not on a blocked (aggregator) host. Keep in step with Job.can_apply_direct in models.py."""
    import re

    from apps.verification.models import get_blocked_domains

    today = timezone.localdate()
    qs = (
        queryset.filter(apply_url_verified=True, is_expired=False, quality_state__in=Job.QUALITY_ACTIVE_STATES)
        .exclude(direct_apply_url__isnull=True).exclude(direct_apply_url="")
        .filter(Q(deadline__isnull=True) | Q(deadline__gte=today))
    )
    for domain in get_blocked_domains():
        host = (domain or "").strip().lower().lstrip(".")
        if host:
            qs = qs.exclude(direct_apply_url__iregex=r"^https?://([^/]*\.)?" + re.escape(host) + r"([:/?#]|$)")
    return qs



from django.core.validators import MaxValueValidator, MinValueValidator  # noqa: E402

_SALARY_BOUNDS = [MinValueValidator(0), MaxValueValidator(10**9)]

class JobFilter(django_filters.FilterSet):
    """Advanced filtering for job listings"""
    
    # Text search
    q = django_filters.CharFilter(method="filter_search", label="Search query")
    
    # Location
    work_mode = django_filters.CharFilter(field_name="location_type", lookup_expr="exact")
    location = django_filters.CharFilter(field_name="location", lookup_expr="icontains")
    location_in = django_filters.CharFilter(method="filter_location_in", label="Multiple locations")
    
    # Category/Industry
    industry = django_filters.CharFilter(field_name="industry", lookup_expr="exact")
    
    # Experience
    seniority = django_filters.CharFilter(field_name="experience_level", lookup_expr="exact")
    
    # Employment type
    employment_type = django_filters.MultipleChoiceFilter(
        field_name="employment_type",
        choices=[
            ('full_time', 'Full Time'),
            ('part_time', 'Part Time'),
            ('contract', 'Contract'),
            ('internship', 'Internship'),
            ('freelance', 'Freelance'),
        ]
    )
    
    # Company
    company = django_filters.CharFilter(field_name="company__slug", lookup_expr="exact")
    
    # Tags
    tag = django_filters.CharFilter(method="filter_tag", label="Tag slug")
    tags = django_filters.CharFilter(method="filter_tags", label="Multiple tags")
    
    # Salary
    salary_min = django_filters.NumberFilter(field_name="salary_min", lookup_expr="gte", validators=_SALARY_BOUNDS)
    salary_max = django_filters.NumberFilter(field_name="salary_max", lookup_expr="lte", validators=_SALARY_BOUNDS)
    has_salary = django_filters.BooleanFilter(method="filter_has_salary", label="Has salary info")
    
    # Country (location text; see COUNTRY_TERMS) and the Apply gate
    country = django_filters.CharFilter(method="filter_country", label="Country code (EG, SA, AE, ...)")
    city = django_filters.CharFilter(method="filter_city", label="City key (cairo, riyadh, dubai, ...)")
    mena_remote = django_filters.BooleanFilter(method="filter_mena_remote", label="Remote jobs open to MENA")
    source = django_filters.CharFilter(method="filter_source", label="Source slug (active sources only)")
    direct_only = django_filters.BooleanFilter(method="filter_direct_only", label="Only jobs with a verified direct apply link")

    # Date posted
    posted_within = django_filters.NumberFilter(method="filter_posted_within", label="Days since posted")
    
    # Status
    status = django_filters.CharFilter(field_name="status", lookup_expr="exact")
    
    # Legitimacy
    min_legitimacy = django_filters.NumberFilter(field_name="legitimacy_score", lookup_expr="gte")

    class Meta:
        model = Job
        fields = ["work_mode", "industry", "seniority", "status", "employment_type"]

    def filter_search(self, queryset, name, value):
        """Full-text search across multiple fields"""
        return queryset.filter(
            Q(title__icontains=value)
            | Q(description__icontains=value)
            | Q(location__icontains=value)
            | Q(company__name__icontains=value)
        )

    def filter_tag(self, queryset, name, value):
        """Filter by single tag slug"""
        return queryset.filter(tags__slug=value)

    def filter_tags(self, queryset, name, value):
        """Filter by multiple tags (comma-separated)"""
        tags = [tag.strip() for tag in value.split(',')]
        for tag in tags:
            queryset = queryset.filter(tags__slug__icontains=tag)
        return queryset

    def filter_location_in(self, queryset, name, value):
        """Filter by multiple locations (comma-separated)"""
        locations = [loc.strip() for loc in value.split(',')]
        query = Q()
        for loc in locations:
            query |= Q(location__icontains=loc)
        return queryset.filter(query)

    def filter_has_salary(self, queryset, name, value):
        """Filter jobs that have salary information"""
        if value:
            return queryset.filter(
                Q(salary_min__isnull=False) | Q(salary_max__isnull=False)
            )
        return queryset.filter(salary_min__isnull=True, salary_max__isnull=True)

    def filter_country(self, queryset, name, value):
        terms = COUNTRY_TERMS.get((value or "").strip().upper())
        if not terms:
            return queryset
        return queryset.filter(location_matches(terms))

    def filter_city(self, queryset, name, value):
        terms = CITY_TERMS.get((value or "").strip().lower())
        if not terms:
            return queryset
        return queryset.filter(location_matches(terms))

    def filter_mena_remote(self, queryset, name, value):
        if not value:
            return queryset
        terms = list(MENA_REGION_TERMS)
        for country_terms in COUNTRY_TERMS.values():
            terms.extend(country_terms)
        return queryset.filter(Q(location_type="remote") | Q(work_arrangement="remote")).filter(location_matches(terms))

    def filter_source(self, queryset, name, value):
        from apps.jobs.models import Source

        slug = (value or "").strip()
        if not slug or not Source.objects.filter(slug=slug, is_active=True).exists():
            return queryset
        return queryset.filter(source__slug=slug)

    def filter_direct_only(self, queryset, name, value):
        return direct_apply_only(queryset) if value else queryset

    def filter_posted_within(self, queryset, name, value):
        """Filter jobs posted within N days"""
        # NumberFilter hands over a Decimal, which timedelta refuses (every posted_within call used to 500).
        days = int(value)
        if days <= 0:
            return queryset
        cutoff_date = timezone.now() - timedelta(days=days)
        # Convert to date for comparison with posted_at (DateField)
        cutoff_date = cutoff_date.date()
        return queryset.filter(posted_at__gte=cutoff_date)

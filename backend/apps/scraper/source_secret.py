"""Which tenant string a connector receives for a Source, and how a slug is shown in logs.

Source.slug is public: it ends up in logs, audit rows and company identity rows. A connector secret (the Comeet
careers token) lives in scraper.SourceCredential, encrypted, and is joined to the slug only here, in memory,
right before the connector call.
"""


def base_slug(source) -> str:
    """Source.slug without the "-<platform>" suffix."""
    platform = (getattr(source, "ats_platform", "") or "").lower()
    slug = getattr(source, "slug", "") or ""
    if platform and slug.endswith(f"-{platform}"):
        slug = slug[: -len(f"-{platform}")]
    return slug


def public_slug(slug: str) -> str:
    """The part of a slug that is safe to log or store. Drops anything after ':' (a legacy "uid:token" slug)."""
    return (slug or "").split(":", 1)[0]


def connector_slug(source) -> str:
    """The tenant string handed to the platform connector."""
    slug = base_slug(source)
    if (getattr(source, "ats_platform", "") or "").lower() == "comeet" and ":" not in slug and getattr(source, "pk", None):
        from apps.scraper.models import SourceCredential

        secret = SourceCredential.objects.filter(source_id=source.pk).values_list("secret", flat=True).first()
        if secret:
            return f"{slug}:{secret}"
    return slug

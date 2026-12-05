# 0003. JSON-LD JobPosting extraction without extruct

Status: accepted (spec 03, task 5)

## Context
Spec 03 suggests `extruct` for structured data. Careers pages need only one
format: JSON-LD `JobPosting`, in `<script type="application/ld+json">` blocks.

## Decision
Implement `apps/scraper/pipeline/jsonld.py` with `beautifulsoup4` and `json`,
both already pinned. No new dependency.

## Why
- `extruct` pulls in `lxml`, `rdflib`, `mf2py`, `w3lib` and others, which
  widens the supply-chain and image-size surface for a single script tag.
- We do not need microdata, RDFa, OpenGraph or microformats for job pages.
- Handling single objects, lists, `@graph`, nested `ItemList` and malformed
  JSON takes about 150 lines and is fully unit-tested.

## When to add extruct
Add it (with a pinned version and a new decision record) if we must extract
JobPosting from microdata or RDFa, or if JSON-LD edge cases (for example
JSON-LD with remote `@context` handling) outgrow this module.

## Safety
Page content is untrusted data. It is parsed only, never executed, and no URL
inside it is fetched by the extractor.

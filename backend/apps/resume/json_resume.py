"""
JSON Resume (jsonresume.org schema v1.0.0) mapper for the Resume model. [SHC-07]

JSON Resume is the exchange format; the Resume model stays the store.
Nothing here writes to the database: ``from_json_resume`` returns a dict of
model-field updates and the caller decides whether to save them.

Text is passed through untouched, so Arabic (and any other Unicode) survives a
round trip. Serialise with ``ensure_ascii=False`` to keep it readable.

shortcut: validation checks the shapes this mapper reads (types, list sizes),
not the full jsonresume.org JSON Schema; upgrade if strict conformance is needed.
"""
SCHEMA_URL = "https://raw.githubusercontent.com/jsonresume/resume-schema/v1.0.0/schema.json"

# JSON Resume top-level sections that have no Resume field. They are reported, never stored.
UNMAPPED_SECTIONS = ("awards", "volunteer", "publications", "references")
LIST_SECTIONS = (
    "work", "education", "skills", "languages", "projects", "certificates", "interests",
) + UNMAPPED_SECTIONS

MAX_ITEMS = 200
MAX_TEXT = 20000

UPDATE_FIELDS = (
    "personal_info", "summary", "experience", "education", "skills",
    "projects", "certifications", "languages", "interests",
)


class JsonResumeError(ValueError):
    """Raised by from_json_resume; ``errors`` is a list of readable messages."""

    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


def _s(value):
    return value if isinstance(value, str) else ""


def _strs(items):
    return [x for x in (i if isinstance(i, str) else "" for i in items or []) if x]


def to_json_resume(resume):
    """Build a JSON Resume dict from a Resume instance. Read-only."""
    info = resume.personal_info or {}
    basics = {"name": _s(info.get("full_name")), "summary": resume.summary or ""}
    for src, dst in (("email", "email"), ("phone", "phone"), ("website", "url")):
        if info.get(src):
            basics[dst] = info[src]
    if info.get("location"):
        basics["location"] = {"address": info["location"]}
    profiles = [
        {"network": net, "url": info[key]}
        for key, net in (("linkedin", "LinkedIn"), ("github", "GitHub"))
        if info.get(key)
    ]
    if profiles:
        basics["profiles"] = profiles

    work = []
    for e in resume.experience or []:
        item = {"name": _s(e.get("company")), "position": _s(e.get("title")),
                "summary": _s(e.get("description"))}
        if e.get("start_date"):
            item["startDate"] = e["start_date"]
        if e.get("end_date") and not e.get("current"):
            item["endDate"] = e["end_date"]
        work.append(item)

    education = []
    for e in resume.education or []:
        item = {"institution": _s(e.get("school")), "studyType": _s(e.get("degree")),
                "area": _s(e.get("field"))}
        if e.get("start_date"):
            item["startDate"] = e["start_date"]
        if e.get("end_date") and not e.get("current"):
            item["endDate"] = e["end_date"]
        if e.get("gpa"):
            item["score"] = e["gpa"]
        education.append(item)

    projects = []
    for p in resume.projects or []:
        item = {"name": _s(p.get("name")), "description": _s(p.get("description"))}
        if p.get("url"):
            item["url"] = p["url"]
        if p.get("technologies"):
            item["keywords"] = _strs(p["technologies"])
        projects.append(item)

    return {
        "$schema": SCHEMA_URL,
        "basics": basics,
        "work": work,
        "volunteer": [],
        "education": education,
        "awards": [],
        "certificates": [{"name": c} for c in _strs(resume.certifications)],
        "publications": [],
        "skills": [{"name": s} for s in _strs(resume.skills)],
        "languages": [{"language": x} for x in _strs(resume.languages)],
        "interests": [{"name": i} for i in _strs(resume.interests)],
        "references": [],
        "projects": projects,
        "meta": {"version": "v1.0.0", "canonical": SCHEMA_URL},
    }


def validate_json_resume(data):
    """Return a list of error strings (empty when the shapes are acceptable)."""
    if not isinstance(data, dict):
        return ["Document must be a JSON object."]
    errors = []

    def check_obj(path, obj):
        for k, v in obj.items():
            if isinstance(v, str) and len(v) > MAX_TEXT:
                errors.append(f"{path}.{k} is too long.")

    basics = data.get("basics")
    if basics is not None:
        if not isinstance(basics, dict):
            errors.append("basics must be an object.")
        else:
            check_obj("basics", basics)
            for k in ("name", "email", "phone", "url", "summary", "label"):
                if k in basics and not isinstance(basics[k], str):
                    errors.append(f"basics.{k} must be a string.")
            loc = basics.get("location")
            if loc is not None and not isinstance(loc, dict):
                errors.append("basics.location must be an object.")
            profiles = basics.get("profiles", [])
            if not isinstance(profiles, list) or not all(isinstance(p, dict) for p in profiles):
                errors.append("basics.profiles must be a list of objects.")
    for name in LIST_SECTIONS:
        items = data.get(name)
        if items is None:
            continue
        if not isinstance(items, list):
            errors.append(f"{name} must be a list.")
        elif len(items) > MAX_ITEMS:
            errors.append(f"{name} has more than {MAX_ITEMS} items.")
        elif not all(isinstance(i, dict) for i in items):
            errors.append(f"{name} must contain only objects.")
        else:
            for n, item in enumerate(items):
                check_obj(f"{name}[{n}]", item)
    for name, keys in (
        ("work", ("name", "position", "startDate", "endDate", "summary")),
        ("education", ("institution", "area", "studyType", "startDate", "endDate", "score")),
        ("projects", ("name", "description", "url")),
        ("skills", ("name",)), ("languages", ("language",)),
        ("certificates", ("name",)), ("interests", ("name",)),
    ):
        items = data.get(name)
        if isinstance(items, list) and all(isinstance(i, dict) for i in items):
            for n, item in enumerate(items):
                for k in keys:
                    if k in item and not isinstance(item[k], str):
                        errors.append(f"{name}[{n}].{k} must be a string.")
    return errors


def unmapped_sections(data):
    """Non-empty JSON Resume sections that Resume has no field for."""
    return [n for n in UNMAPPED_SECTIONS if isinstance(data, dict) and data.get(n)]


def from_json_resume(data):
    """
    Validate a JSON Resume dict and return {resume field: new value} for the
    sections present in the document. Raises JsonResumeError. Does not save.
    """
    errors = validate_json_resume(data)
    if errors:
        raise JsonResumeError(errors)
    out = {}
    basics = data.get("basics")
    if isinstance(basics, dict):
        info = {"full_name": basics.get("name", ""), "email": basics.get("email", ""),
                "phone": basics.get("phone", ""),
                "location": (basics.get("location") or {}).get("address", "")}
        if basics.get("url"):
            info["website"] = basics["url"]
        for p in basics.get("profiles", []):
            net = str(p.get("network", "")).lower()
            if net in ("linkedin", "github") and p.get("url"):
                info[net] = p["url"]
        out["personal_info"] = info
        if "summary" in basics:
            out["summary"] = basics["summary"]
    if "work" in data:
        out["experience"] = [
            {"id": f"jr-work-{n}", "company": w.get("name", ""), "title": w.get("position", ""),
             "start_date": w.get("startDate", ""), "end_date": w.get("endDate", ""),
             "current": bool(w.get("startDate")) and not w.get("endDate"),
             "description": w.get("summary", "")}
            for n, w in enumerate(data["work"] or [])
        ]
    if "education" in data:
        rows = []
        for n, e in enumerate(data["education"] or []):
            row = {"id": f"jr-edu-{n}", "school": e.get("institution", ""),
                   "degree": e.get("studyType", ""), "field": e.get("area", ""),
                   "start_date": e.get("startDate", ""), "end_date": e.get("endDate", ""),
                   "current": bool(e.get("startDate")) and not e.get("endDate")}
            if e.get("score"):
                row["gpa"] = e["score"]
            rows.append(row)
        out["education"] = rows
    if "projects" in data:
        rows = []
        for n, p in enumerate(data["projects"] or []):
            row = {"id": f"jr-proj-{n}", "name": p.get("name", ""),
                   "description": p.get("description", "")}
            if p.get("url"):
                row["url"] = p["url"]
            kw = _strs(p.get("keywords"))
            if kw:
                row["technologies"] = kw
            rows.append(row)
        out["projects"] = rows
    for section, field, key in (("skills", "skills", "name"), ("certificates", "certifications", "name"),
                                ("languages", "languages", "language"), ("interests", "interests", "name")):
        if section in data:
            out[field] = [v for v in (i.get(key, "") for i in data[section] or []) if v]
    return out


def diff_updates(resume, updates):
    """{field: {"before": old, "after": new}} for fields that would change. Read-only."""
    return {
        f: {"before": getattr(resume, f), "after": new}
        for f, new in updates.items()
        if f in UPDATE_FIELDS and getattr(resume, f) != new
    }

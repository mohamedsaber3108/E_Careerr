"""
JSON Resume (jsonresume.org schema v1.0.0) mapper for the Resume model. [SHC-07]

JSON Resume is the exchange format; the Resume model stays the store.
Nothing here writes to the database: ``from_json_resume`` returns a dict of
model-field updates and the caller decides whether to save them.

Text is passed through untouched, so Arabic (and any other Unicode) survives a
round trip. Serialise with ``ensure_ascii=False`` to keep it readable.

Validation errors are dicts ``{"path", "code", "message"}``: the code is stable,
the message is translated (gettext) for the active language.

shortcut: validation checks the shapes this mapper reads (types, sizes, url
schemes, depth), not the full jsonresume.org JSON Schema; upgrade if strict
conformance is needed.
"""
from urllib.parse import urlparse

from django.utils.translation import gettext as _

SCHEMA_URL = "https://raw.githubusercontent.com/jsonresume/resume-schema/v1.0.0/schema.json"

# JSON Resume top-level sections that have no Resume field. They are reported, never stored.
UNMAPPED_SECTIONS = ("awards", "volunteer", "publications", "references")
LIST_SECTIONS = (
    "work", "education", "skills", "languages", "projects", "certificates", "interests",
) + UNMAPPED_SECTIONS

MAX_ITEMS = 200
MAX_PROFILES = 20
MAX_KEYWORDS = 50
MAX_TEXT = 20000
MAX_URL = 2048
MAX_DEPTH = 6  # document > section list > item > keywords list is 4 levels
MAX_BODY_BYTES = 512 * 1024
URL_SCHEMES = ("http", "https")

UPDATE_FIELDS = (
    "personal_info", "summary", "experience", "education", "skills",
    "projects", "certifications", "languages", "interests",
)

# section -> (string keys, url keys, string-list keys)
ITEM_SHAPES = {
    "work": (("name", "position", "startDate", "endDate", "summary"), ("url",), ()),
    "education": (("institution", "area", "studyType", "startDate", "endDate", "score"), ("url",), ()),
    "projects": (("name", "description"), ("url",), ("keywords",)),
    "skills": (("name",), (), ()),
    "languages": (("language",), (), ()),
    "certificates": (("name",), ("url",), ()),
    "interests": (("name",), (), ()),
    "awards": ((), ("url",), ()),
    "volunteer": ((), ("url",), ()),
    "publications": ((), ("url",), ()),
    "references": ((), (), ()),
}


class JsonResumeError(ValueError):
    """Raised by from_json_resume; ``errors`` is a list of {path, code, message} dicts."""

    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("; ".join(e["message"] for e in self.errors))


def _s(value):
    return value if isinstance(value, str) else ""


def _strs(items):
    if not isinstance(items, list):
        return []
    return [i for i in items if isinstance(i, str) and i]


def _dicts(items):
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


def _g(obj, key):
    """String value of obj[key], '' when missing or null."""
    return obj.get(key) or ""


def to_json_resume(resume):
    """Build a JSON Resume dict from a Resume instance. Read-only; skips malformed stored entries."""
    info = resume.personal_info if isinstance(resume.personal_info, dict) else {}
    basics = {"name": _s(info.get("full_name")), "summary": _s(resume.summary)}
    for src, dst in (("email", "email"), ("phone", "phone"), ("website", "url")):
        if _s(info.get(src)):
            basics[dst] = info[src]
    if _s(info.get("location")):
        basics["location"] = {"address": info["location"]}
    profiles = [
        {"network": net, "url": info[key]}
        for key, net in (("linkedin", "LinkedIn"), ("github", "GitHub"))
        if _s(info.get(key))
    ]
    if profiles:
        basics["profiles"] = profiles

    work = []
    for e in _dicts(resume.experience):
        item = {"name": _s(e.get("company")), "position": _s(e.get("title")),
                "summary": _s(e.get("description"))}
        if _s(e.get("start_date")):
            item["startDate"] = e["start_date"]
        if _s(e.get("end_date")) and not e.get("current"):
            item["endDate"] = e["end_date"]
        work.append(item)

    education = []
    for e in _dicts(resume.education):
        item = {"institution": _s(e.get("school")), "studyType": _s(e.get("degree")),
                "area": _s(e.get("field"))}
        if _s(e.get("start_date")):
            item["startDate"] = e["start_date"]
        if _s(e.get("end_date")) and not e.get("current"):
            item["endDate"] = e["end_date"]
        if _s(e.get("gpa")):
            item["score"] = e["gpa"]
        education.append(item)

    projects = []
    for p in _dicts(resume.projects):
        item = {"name": _s(p.get("name")), "description": _s(p.get("description"))}
        if _s(p.get("url")):
            item["url"] = p["url"]
        if _strs(p.get("technologies")):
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


def _too_deep(data):
    """True when the document nests deeper than MAX_DEPTH. Iterative, so it cannot recurse."""
    stack = [(data, 1)]
    while stack:
        node, depth = stack.pop()
        if isinstance(node, dict):
            children = node.values()
        elif isinstance(node, list):
            children = node
        else:
            continue
        if depth > MAX_DEPTH:
            return True
        stack.extend((c, depth + 1) for c in children if isinstance(c, (dict, list)))
    return False


def validate_json_resume(data):
    """Return a list of {path, code, message} dicts (empty when the shapes are acceptable)."""
    errors = []

    def err(path, code, message):
        errors.append({"path": path, "code": code, "message": message % {"path": path}})

    def check_str(path, value, limit=MAX_TEXT):
        if value is None:
            return
        if not isinstance(value, str):
            err(path, "not_string", _("%(path)s must be a string."))
        elif len(value) > limit:
            err(path, "too_long", _("%(path)s is too long."))

    def check_url(path, value):
        if value is None or value == "":
            return
        check_str(path, value, MAX_URL)
        if isinstance(value, str) and len(value) <= MAX_URL:
            parsed = urlparse(value)
            if (parsed.scheme.lower() not in URL_SCHEMES or not parsed.netloc
                    or any(c.isspace() or ord(c) < 32 for c in value)):
                err(path, "bad_url", _("%(path)s must be a valid http or https URL."))

    def check_list(path, value, limit):
        """True when value is a usable list of at most `limit` items."""
        if value is None:
            return False
        if not isinstance(value, list):
            err(path, "not_list", _("%(path)s must be a list."))
            return False
        if len(value) > limit:
            err(path, "too_many_items", _("%(path)s has too many items."))
            return False
        return True

    def check_obj(path, value):
        if value is None:
            return False
        if not isinstance(value, dict):
            err(path, "not_object", _("%(path)s must be an object."))
            return False
        return True

    if not isinstance(data, dict):
        err("document", "not_object", _("Document must be a JSON object."))
        return errors
    if _too_deep(data):
        err("document", "too_deep", _("Document is nested too deeply."))
        return errors

    basics = data.get("basics")
    if check_obj("basics", basics):
        for k in ("name", "email", "phone", "summary", "label"):
            check_str(f"basics.{k}", basics.get(k))
        check_url("basics.url", basics.get("url"))
        loc = basics.get("location")
        if check_obj("basics.location", loc):
            check_str("basics.location.address", loc.get("address"))
        profiles = basics.get("profiles")
        if check_list("basics.profiles", profiles, MAX_PROFILES):
            for n, p in enumerate(profiles):
                path = f"basics.profiles[{n}]"
                if not isinstance(p, dict):
                    err(path, "not_object", _("%(path)s must be an object."))
                    continue
                check_str(f"{path}.network", p.get("network"))
                check_url(f"{path}.url", p.get("url"))

    for name in LIST_SECTIONS:
        items = data.get(name)
        if not check_list(name, items, MAX_ITEMS):
            continue
        str_keys, url_keys, list_keys = ITEM_SHAPES[name]
        for n, item in enumerate(items):
            path = f"{name}[{n}]"
            if not isinstance(item, dict):
                err(path, "not_object", _("%(path)s must be an object."))
                continue
            for k in str_keys:
                check_str(f"{path}.{k}", item.get(k))
            for k in url_keys:
                check_url(f"{path}.{k}", item.get(k))
            for k in list_keys:
                kw = item.get(k)
                if check_list(f"{path}.{k}", kw, MAX_KEYWORDS):
                    for j, v in enumerate(kw):
                        if not isinstance(v, str):
                            err(f"{path}.{k}[{j}]", "not_string", _("%(path)s must be a string."))
                        else:
                            check_str(f"{path}.{k}[{j}]", v)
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
        info = {"full_name": _g(basics, "name"), "email": _g(basics, "email"),
                "phone": _g(basics, "phone"),
                "location": _g(basics.get("location") or {}, "address")}
        if basics.get("url"):
            info["website"] = basics["url"]
        for p in basics.get("profiles") or []:
            net = _g(p, "network").lower()
            if net in ("linkedin", "github") and p.get("url"):
                info[net] = p["url"]
        out["personal_info"] = info
        if "summary" in basics:
            out["summary"] = _g(basics, "summary")
    if data.get("work") is not None:
        out["experience"] = [
            {"id": f"jr-work-{n}", "company": _g(w, "name"), "title": _g(w, "position"),
             "start_date": _g(w, "startDate"), "end_date": _g(w, "endDate"),
             "current": bool(w.get("startDate")) and not w.get("endDate"),
             "description": _g(w, "summary")}
            for n, w in enumerate(data["work"])
        ]
    if data.get("education") is not None:
        rows = []
        for n, e in enumerate(data["education"]):
            row = {"id": f"jr-edu-{n}", "school": _g(e, "institution"),
                   "degree": _g(e, "studyType"), "field": _g(e, "area"),
                   "start_date": _g(e, "startDate"), "end_date": _g(e, "endDate"),
                   "current": bool(e.get("startDate")) and not e.get("endDate")}
            if e.get("score"):
                row["gpa"] = e["score"]
            rows.append(row)
        out["education"] = rows
    if data.get("projects") is not None:
        rows = []
        for n, p in enumerate(data["projects"]):
            row = {"id": f"jr-proj-{n}", "name": _g(p, "name"), "description": _g(p, "description")}
            if p.get("url"):
                row["url"] = p["url"]
            kw = _strs(p.get("keywords"))
            if kw:
                row["technologies"] = kw
            rows.append(row)
        out["projects"] = rows
    for section, field, key in (("skills", "skills", "name"), ("certificates", "certifications", "name"),
                                ("languages", "languages", "language"), ("interests", "interests", "name")):
        if data.get(section) is not None:
            out[field] = [v for v in (_g(i, key) for i in data[section]) if v]
    return out


def diff_updates(resume, updates):
    """{field: {"before": old, "after": new}} for fields that would change. Read-only."""
    return {
        f: {"before": getattr(resume, f), "after": new}
        for f, new in updates.items()
        if f in UPDATE_FIELDS and getattr(resume, f) != new
    }

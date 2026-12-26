"""Deterministic skill finder for job text and profiles, in English and Arabic.

One canonical name per skill, whole words only: "good" is not Go, "trust" is not Rust, "unless" is not Less.
No model and no network, so it can run on every job at ingestion. Extend SKILLS, not the callers.
"""
from __future__ import annotations

import re
from functools import lru_cache

# canonical name -> other spellings. The canonical name itself always counts.
SKILLS: dict[str, tuple[str, ...]] = {
    # office, finance, operations
    "Excel": ("microsoft excel", "ms excel", "اكسل", "إكسل", "اكسيل"),
    "Power BI": ("powerbi", "باور بي اي"),
    "Tableau": (), "SAP": (), "Odoo": ("اودو", "أودو"), "QuickBooks": ("quick books",),
    "Accounting": ("محاسبة", "المحاسبة"), "Bookkeeping": ("مسك الدفاتر",), "Financial Analysis": ("تحليل مالي",),
    "IFRS": (), "Payroll": ("مرتبات",), "Auditing": ("internal audit", "external audit", "مراجعة حسابات"),
    "Procurement": ("purchasing", "مشتريات"), "Supply Chain": ("supply chain management", "سلاسل الامداد"),
    "Project Management": ("ادارة المشاريع", "إدارة المشاريع"), "Agile": (), "Scrum": (), "Jira": (),
    # customer, sales, marketing, people
    "Customer Service": ("customer support", "خدمة العملاء", "خدمة عملاء"),
    "Sales": ("مبيعات", "المبيعات"), "CRM": ("salesforce", "hubspot"),
    "Digital Marketing": ("تسويق رقمي", "التسويق الرقمي"), "SEO": (), "Google Ads": ("google adwords",),
    "Content Writing": ("copywriting", "كتابة محتوى"), "Social Media": ("سوشيال ميديا",),
    "Recruitment": ("recruiting", "talent acquisition", "توظيف"),
    # data and software
    "SQL": (), "PostgreSQL": ("postgres",), "MySQL": (), "MongoDB": (), "Redis": (), "Data Analysis": ("تحليل بيانات", "تحليل البيانات"),
    "Machine Learning": ("تعلم الالة",), "Python": ("بايثون",), "Java": (), "JavaScript": ("javascript es6",),
    "TypeScript": (), "C#": (), "C++": (), "PHP": (), "Laravel": (), "Ruby": (), "Kotlin": (), "Swift": (),
    "React": ("reactjs", "react.js"), "Angular": (), "Vue.js": ("vuejs", "vue"), "Node.js": ("nodejs",),
    "Django": (), "Flask": (), "Spring Boot": ("spring framework",), ".NET": ("dotnet", "asp.net"),
    "Docker": (), "Kubernetes": ("k8s",), "Terraform": (), "AWS": ("amazon web services",),
    "Azure": (), "GCP": ("google cloud",), "Linux": (), "Git": (), "HTML": ("html5",), "CSS": ("css3",),
    "GraphQL": (), "REST APIs": ("rest api", "restful"), "Microservices": (), "CI/CD": (), "Apache Spark": ("pyspark", "spark sql"),
    "Kafka": (), "Airflow": (), "Snowflake": (), "Databricks": (), "PyTorch": (), "TensorFlow": (), "LLMs": ("llm", "large language models"),
    "Penetration Testing": ("pentesting",), "Selenium": (), "Manual Testing": ("software testing", "اختبار البرمجيات"),
    "Android": (), "iOS": (), "Flutter": (),
    # trades, health, teaching, hospitality
    "PLC": (), "Electrical Maintenance": ("صيانة كهربائية",), "HSE": ("السلامة والصحة المهنية",), "Nursing": ("تمريض",),
    "Teaching": ("تدريس",), "Food Safety": ("haccp", "سلامة الغذاء"), "Data Entry": ("ادخال بيانات", "إدخال بيانات"),
    "Figma": (), "Photoshop": ("فوتوشوب",), "Illustrator": (), "AutoCAD": ("اوتوكاد", "أوتوكاد"), "Revit": (),
}
# Words that are also ordinary English. They count only beside a word that shows the meaning.
IN_CONTEXT = {
    "Go": r"\bgolang\b|\(go\)|\bgo\s+(?:language|programming|developer|engineer|services?|microservices)\b",
    "Rust": r"\brust\s+(?:language|programming|developer|engineer|crates?)\b|\b(?:in|with)\s+rust\b",
    "R": r"\bR\s+(?:programming|language|studio)\b|\bRStudio\b|\bR\s*(?:,|/|and|or)\s*Python\b|\bPython\s*(?:,|/|and|or)\s*R\b",
}
# Names of departments as much as skills: "partner with Sales", "our recruiting process". They count in the title, or
# in a sentence that asks for experience.
DEPARTMENTS = {"Sales", "Accounting", "Recruitment", "Procurement", "Customer Service", "Project Management", "Supply Chain",
               "Teaching", "Social Media"}
_ASKS = re.compile(r"experience|background in|knowledge of|proficien|skill|years|degree|خبرة|إجادة|اجادة|معرفة|سنوات|مهارات",
                   re.IGNORECASE)
_LETTER = r"A-Za-z0-9_\u0621-\u064A"


def _pattern(term: str) -> str:
    # Arabic takes a joined "ال" or "و/ب/ل" in front; Latin must stand alone. "+", "#" and "." are part of names.
    lead = r"(?:[وبلف]?(?:ال)?)" if re.search(r"[\u0621-\u064A]", term) else ""
    return rf"(?<![{_LETTER}#+.]){lead}{re.escape(term)}(?![{_LETTER}#+])"


@lru_cache(maxsize=1)
def _compiled():
    out = [(name, re.compile("|".join(_pattern(t) for t in (name, *also)), re.IGNORECASE))
           for name, also in SKILLS.items()]
    out = [(n, p) for n, p in out if n != "Excel"]  # "a place where everyone can excel"
    out.append(("Excel", re.compile(r"\bExcel\b|\bEXCEL\b|(?i:\b(?:microsoft|ms|word,|advanced) excel\b)|[اإ]كسي?ل")))
    out += [(name, re.compile(p, 0 if name == "R" else re.IGNORECASE)) for name, p in IN_CONTEXT.items()]
    return out


@lru_cache(maxsize=1)
def _aliases() -> dict[str, str]:
    table = {name.lower(): name for name in (*SKILLS, *IN_CONTEXT)}
    table.update({a.lower(): name for name, also in SKILLS.items() for a in also})
    table["golang"] = "Go"
    return table


def canonical(name: str) -> str:
    """The canonical spelling of one skill name; an unknown name comes back trimmed."""
    text = " ".join(str(name or "").split())
    return _aliases().get(text.lower(), text)


def _sentence(text: str, hit) -> str:
    start = max(text.rfind("\n", 0, hit.start()), text.rfind(". ", 0, hit.start())) + 1
    ends = [e for e in (text.find("\n", hit.end()), text.find(". ", hit.end())) if e != -1]
    return text[start:min(ends) if ends else len(text)].strip()


def find(text: str, title: str = "", employer: str = "") -> list[dict]:
    """[{"skill", "sentence"}] for each skill the title or text names, once each, with the words it was found in.

    `employer` is left out of the result: a job at Figma names Figma in every paragraph.
    """
    text = f"{title}\n{text or ''}" if title else text or ""
    out = []
    for name, pattern in _compiled():
        if name.lower() == employer.strip().lower():
            continue
        for hit in pattern.finditer(text):
            sentence = _sentence(text, hit)
            if name not in DEPARTMENTS or hit.start() < len(title) or _ASKS.search(sentence):
                out.append({"skill": name, "sentence": sentence[:200]})
                break
    return out

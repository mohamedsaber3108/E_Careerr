"""
Arabic versions of the fixed messages Rashid's tools return (errors, empty results, confirmations).

The registry swaps a message for its Arabic version when the caller's language is Arabic. Each Arabic text is
written for Arabic readers, not translated word for word. Messages with a value inside (a job id, a company)
are matched by pattern. A new fixed message must be added here too: tests_arabic_parity.py checks every
literal message in tool_registry.py.
"""
from __future__ import annotations

import re

FIXED = {
    "User not authenticated.": "يجب تسجيل الدخول أولًا.",
    "Job search is temporarily unavailable. Please try again shortly.":
        "البحث عن الوظائف غير متاح مؤقتًا. يُرجى المحاولة بعد قليل.",
    "No jobs found matching your criteria.": "لم أجد وظائف تطابق ما تبحث عنه.",
    "User not found.": "لم يُعثر على المستخدم.",
    "Could not perform skill gap analysis. Please add target roles and skills to your career profile first.":
        "تعذّر تحليل فجوة المهارات. أضف أولًا الوظائف التي تستهدفها ومهاراتك إلى ملفك المهني.",
    "No skill gaps found, or your profile has no target roles yet. Add target roles to your career profile for a "
    "detailed analysis.":
        "لم تظهر فجوات في المهارات، أو أن ملفك لا يضم وظائف مستهدفة بعد. أضف الوظائف التي تستهدفها لتحصل على تحليل مفصل.",
    "No career profile found. Please complete your profile first.": "لا يوجد ملف مهني بعد. أكمل ملفك أولًا.",
    "Recommendations are switched off right now.": "التوصيات متوقفة حاليًا.",
    "Recommendations are temporarily unavailable. Please try again shortly.":
        "التوصيات غير متاحة مؤقتًا. يُرجى المحاولة بعد قليل.",
    "No recommendations available yet. Complete your profile and add skills to get personalized recommendations.":
        "لا توجد توصيات بعد. أكمل ملفك وأضف مهاراتك لتصلك توصيات تناسبك.",
    "Salary data exists but amounts are not available.": "توجد بيانات رواتب، لكن المبالغ غير متوفرة.",
    "No CV found. Please upload your CV first.": "لم أجد سيرة ذاتية. ارفع سيرتك الذاتية أولًا.",
    "Could not review the CV right now. Please try again shortly.":
        "تعذّرت مراجعة السيرة الذاتية الآن. يُرجى المحاولة بعد قليل.",
    "Could not write the cover letter right now. Please try again shortly.":
        "تعذّرت كتابة خطاب التقديم الآن. يُرجى المحاولة بعد قليل.",
    "Could not generate LinkedIn suggestions right now. Please try again shortly.":
        "تعذّر إعداد اقتراحات لينكدإن الآن. يُرجى المحاولة بعد قليل.",
    "Could not generate course recommendations right now. Please try again shortly.":
        "تعذّر إعداد ترشيحات الدورات الآن. يُرجى المحاولة بعد قليل.",
    "Tell me which role you want to practise for.": "أخبرني بالوظيفة التي تريد التدرّب على مقابلتها.",
    "Tell me which job title or keyword to watch.": "أخبرني بالمسمى الوظيفي أو الكلمة التي تريد متابعتها.",
    "Frequency must be instant, daily or weekly.": "اختر عدد مرات التنبيه: فوري أو يومي أو أسبوعي.",
}

PATTERNS = [
    (re.compile(r"^Tool '(.+)' not found\.$"), "الأداة «{0}» غير موجودة."),
    (re.compile(r"^Could not complete '(.+)' right now\. Please try again shortly\.$"),
     "تعذّر تنفيذ «{0}» الآن. يُرجى المحاولة بعد قليل."),
    (re.compile(r"^Job with ID (.+) not found\.$"), "لم أجد وظيفة بالمعرّف {0}."),
    (re.compile(r"^No salary data available for (.+?) in (.+)\.$"), "لا تتوفر بيانات رواتب لوظيفة {0} في {1}."),
    (re.compile(r"^No salary data available for (.+)\.$"), "لا تتوفر بيانات رواتب لوظيفة {0}."),
    (re.compile(r"^No insider connections found at (.+)\.$"), "لم أجد معارف لك داخل {0}."),
    (re.compile(r"^Could not find connections: (.+)$"), "تعذّر البحث عن المعارف: {0}"),
    (re.compile(r"^Interview type must be one of: (.+)\.$"), "اختر نوع المقابلة من: {0}."),
    (re.compile(r"^Nothing saved: (.+)\.$"), "لم يُحفظ شيء: {0}."),
    (re.compile(r"^Saved to memory \((\w+)\): (.+)\. The user can delete it any time\.$", re.S),
     "حُفظ في الذاكرة ({0}): {1}. يمكنك حذفه في أي وقت."),
]


_KIND_AR = {"behavioral": "سلوكية", "technical": "تقنية", "coding": "برمجة", "system_design": "تصميم أنظمة",
            "case_study": "دراسة حالة"}
_LEVEL_AR = {"easy": "سهل", "medium": "متوسط", "hard": "صعب"}
_FREQ_AR = {"instant": "فوري", "daily": "يومي", "weekly": "أسبوعي"}
_PRACTICE = re.compile(r"^(You already had this practice open\.|Practice session created\.) Saved: (\w+) interview for "
                       r"(.+), (\w+) level\. Open the Interviews page to start it\.$", re.S)
_ALERT = re.compile(r'^(Alert created\.|You already had this alert\.) Saved: "(.+)"(?: \((\w+)\))?, (\w+), (on|paused)\.$', re.S)


def _practice(m) -> str:
    note = "لديك جلسة التدريب هذه مفتوحة بالفعل." if m.group(1).startswith("You already") else "أُنشئت جلسة التدريب."
    kind, role, level = m.group(2), m.group(3), m.group(4)
    return (f"{note} الحفظ: مقابلة {_KIND_AR.get(kind, kind)} لوظيفة {role}، المستوى {_LEVEL_AR.get(level, level)}. "
            "افتح صفحة المقابلات لتبدأها.")


def _alert(m) -> str:
    note = "أُنشئ التنبيه." if m.group(1).startswith("Alert") else "لديك هذا التنبيه بالفعل."
    keyword, mode, freq, on = m.group(2), m.group(3), m.group(4), m.group(5)
    where = f" ({mode})" if mode else ""
    state = "مفعّل" if on == "on" else "متوقف مؤقتًا"
    return f"{note} الحفظ: «{keyword}»{where}، {_FREQ_AR.get(freq, freq)}، {state}."


def arabic(text: str) -> str | None:
    """The Arabic version of a fixed tool message, or None when `text` is not one."""
    if text in FIXED:
        return FIXED[text]
    for pattern, template in PATTERNS:
        m = pattern.match(text or "")
        if m:
            return template.format(*m.groups())
    for pattern, build in ((_PRACTICE, _practice), (_ALERT, _alert)):
        m = pattern.match(text or "")
        if m:
            return build(m)
    return None

"""AI-11: Arabic and English name and address masking in the PII step.

Precision/recall are measured on the labelled lines below and printed (run with -s to see them).
Minimum thresholds (documented in docs/DATA_FLOW.md): precision >= 0.90, recall >= 0.85.
Masking only: these numbers are no claim of legal compliance.
"""
from apps.intelligence import pii

MIN_PRECISION = 0.90
MIN_RECALL = 0.85

# (text, strings that must be gone, number of markers expected, strings that must stay)
CASES = [
    # --- should redact: Arabic names
    ("تواصل مع الأستاذ أحمد محمد علي بخصوص الوظيفة", ["أحمد محمد علي"], 1, ["الوظيفة"]),
    ("المهندس خالد عبد الرحمن مسؤول عن المشروع", ["خالد", "عبد الرحمن"], 1, ["المشروع"]),
    ("قال الدكتورة منى السيد إن النتائج جيدة", ["منى"], 1, ["النتائج جيدة"]),
    ("د. سامي حسن يشرف على الرسالة", ["سامي"], 1, ["الرسالة"]),
    ("محمد ابن أحمد يعمل في القاهرة", ["أحمد"], 1, ["القاهرة"]),
    ("نور بنت علي تقدمت للوظيفة", ["علي"], 1, ["نور", "للوظيفة"]),
    ("أبو خالد هو صاحب المكتب", ["خالد"], 1, ["صاحب المكتب"]),
    ("اتصل بـ أم يوسف غدا", ["يوسف"], 1, ["غدا"]),
    ("اسمي ياسر إبراهيم وأعمل مبرمجا", ["ياسر", "إبراهيم"], 1, ["مبرمجا"]),
    ("الاسم: هبة محمود", ["هبة", "محمود"], 1, ["الاسم"]),
    ("السيد حاتم فوزي حضر الاجتماع", ["حاتم"], 1, ["الاجتماع"]),
    # --- should redact: English names
    ("Hello, my name is Omar Hassan and I am an engineer.", ["Omar", "Hassan"], 1, ["engineer"]),
    ("Name: Sara Ali\nSkills: Python", ["Sara", "Ali"], 1, ["Skills: Python"]),
    ("My name is Layla.", ["Layla"], 1, []),
    ("First Name: Karim", ["Karim"], 1, []),
    # --- should redact: CV header (name first line, contact after it)
    ("محمود سعيد عطية\nahmed@example.com\nمهندس برمجيات", ["محمود", "عطية"], 1, ["مهندس برمجيات"]),
    ("John Smith\nPhone: +20 100 123 4567\nSoftware Engineer", ["John", "Smith"], 1, ["Software Engineer"]),
    # --- should redact: Arabic addresses
    ("أسكن في شارع التحرير رقم 15 الدقي", ["شارع التحرير", "15"], 1, []),
    ("العنوان: 12 شارع الهرم، عمارة 4، شقة 9", ["الهرم", "عمارة 4", "شقة 9"], 1, []),
    ("ش. فيصل برج النور الدور الثالث", ["فيصل", "برج النور", "الدور الثالث"], 1, []),
    ("حي المعادي الجديدة", ["المعادي"], 1, []),
    ("منطقة الرحاب كمبوند مدينتي", ["الرحاب", "مدينتي"], 1, []),
    ("الرمز البريدي: 11511", ["11511"], 1, []),
    # --- should redact: English addresses
    ("Lives at 25 Tahrir Street, Cairo", ["25 Tahrir Street"], 1, ["Cairo"]),
    ("Apt 12, Building 7, Nasr Road", ["Apt 12", "Building 7"], 1, []),
    ("Postal code: 12345", ["12345"], 1, []),
    ("Send to P.O. Box 4321", ["4321"], 1, []),
    # --- must not redact: job titles, companies, cities, general text
    ("مهندس برمجيات في شركة أوراكل", [], 0, ["مهندس برمجيات", "أوراكل"]),
    ("عملت مدير مشاريع في القاهرة والرياض", [], 0, ["مدير مشاريع", "القاهرة", "الرياض"]),
    ("Software Engineer at Vodafone, Cairo", [], 0, ["Software Engineer", "Vodafone", "Cairo"]),
    ("Senior Accountant, Riyadh, 2019 - 2023", [], 0, ["Senior Accountant", "Riyadh"]),
    ("أستاذ مساعد في كلية الهندسة", [], 0, ["أستاذ مساعد", "كلية الهندسة"]),
    ("السفر إلى أبو ظبي ودبي للعمل", [], 0, ["أبو ظبي", "دبي"]),
    ("خبرة في منطقة الشرق الأوسط", [], 0, ["الشرق الأوسط"]),
    ("لعبت الدور القيادي في الفريق", [], 0, ["الدور القيادي"]),
    ("هل تفضل العمل عن بعد أم لا", [], 0, ["أم لا"]),
    ("Led a team of 5 engineers and improved sales by 20%", [], 0, ["Led a team", "20%"]),
    ("The company name: Acme Corp", [], 0, ["Acme Corp"]),
    ("Experience with Python, Django and PostgreSQL", [], 0, ["Python", "Django"]),
    ("خريج جامعة القاهرة كلية الحاسبات", [], 0, ["جامعة القاهرة"]),
    ("Please review my CV and suggest improvements", [], 0, ["review my CV"]),
    ("Hello World\nthanks", [], 0, ["Hello World"]),
]

MARKERS = ("[NAME]", "[ADDRESS]")


def _count(s):
    return sum(s.count(m) for m in MARKERS)


def test_case_set_size():
    assert len(CASES) >= 30


def test_precision_recall_thresholds():
    tp = produced = gone_ok = gone_all = 0
    fp_keep = 0
    failures = []
    for text, gone, expected_markers, keep in CASES:
        out = pii.redact_pii(text, names_addresses=True)
        n = _count(out)
        produced += n
        tp += min(n, expected_markers)
        for g in gone:
            gone_all += 1
            if g in out:
                failures.append(("leak", text, g))
            else:
                gone_ok += 1
        for k in keep:
            if k not in out:
                fp_keep += 1
                failures.append(("over-redacted", text, k))
    precision = (tp - fp_keep) / produced if produced else 1.0
    recall = gone_ok / gone_all
    print(f"AI-11 lines={len(CASES)} precision={precision:.3f} recall={recall:.3f} "
          f"(markers={produced}, leaks={gone_all - gone_ok}, over-redacted={fp_keep})")
    for f in failures:
        print("  ", f)
    assert precision >= MIN_PRECISION, failures
    assert recall >= MIN_RECALL, failures


def test_known_names_from_profile_are_masked():
    out = pii.redact_pii("Reviewed by Mostafa Kamel. مصطفى كامل قدم الطلب", names_addresses=True,
                         known_names=["Mostafa Kamel", "مصطفى كامل"])
    assert "Mostafa" not in out and "Kamel" not in out and "مصطفى" not in out
    assert out.count("[NAME]") == 2


def test_default_call_is_unchanged():
    text = "الأستاذ أحمد محمد، شارع التحرير 15، my name is Omar"
    assert pii.redact_pii(text) == text


def test_phone_and_email_still_masked_with_names_on():
    out = pii.redact_pii("اسمي ياسر a@b.com 01012345678", names_addresses=True)
    assert "[email]" in out and "[phone]" in out and "[NAME]" in out

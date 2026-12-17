"""AI-11: Arabic and English name and address masking in the PII step.

All numbers here are SELF-MEASURED by the author on short hand-written lines, not on real CVs and not by an
independent party. Two sets, printed separately (run with -s):
  CASES     the lines the patterns were written and tuned against (optimistic).
  HELD_OUT  lines written afterwards and not used to tune the patterns (the more honest figure).
Measures: marker precision (markers that were expected / markers produced), keep rate (strings that must stay and
did stay), recall (strings that must go and did go). Thresholds are documented in docs/DATA_FLOW.md.
Masking only: these numbers are no claim of legal compliance.
"""
from apps.intelligence import pii

MIN_PRECISION = 0.90
MIN_KEEP = 0.90
MIN_RECALL = 0.85
HELD_MIN_PRECISION = 0.80  # the held-out set is allowed to score lower than the tuned set
HELD_MIN_KEEP = 0.85
HELD_MIN_RECALL = 0.70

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

HELD_OUT = [
    # --- should redact
    ("أرسل الطلب إلى المهندس طارق فؤاد اليوم", ["طارق", "فؤاد"], 1, ["الطلب", "اليوم"]),
    ("اسمي نادين سمير مصطفى", ["نادين", "سمير", "مصطفى"], 1, []),
    ("الاسم الكامل: عمرو عبد العزيز", ["عمرو", "العزيز"], 1, []),
    ("بنت عبد الله محمد الفقي تقدمت للوظيفة", ["الفقي"], 1, ["للوظيفة"]),
    ("الأستاذ فتحي الدسوقي مدير التدريب", ["فتحي"], 1, ["مدير التدريب"]),
    ("Contact Dr. Hana Ibrahim for details", ["Hana"], 1, ["details"]),
    # the next two lines were added WITH the issue-188 fix, so they are tuned, not held out
    ("Please call Dr. Hana tomorrow", ["Hana"], 1, ["tomorrow"]),
    ("بنت محمد أحمد علي حسن تقدمت للوظيفة", ["حسن"], 1, ["للوظيفة"]),
    ("My name is Ziad Farouk Nabil", ["Ziad", "Farouk", "Nabil"], 1, []),
    ("Name: Mariam Adel\nEmail: m@x.org", ["Mariam"], 1, ["Email"]),
    ("عنوان السكن: 7 شارع الجمهورية، الإسكندرية", ["الجمهورية"], 1, ["الإسكندرية"]),
    ("Office: 14 Salah Salem Road, Nasr City", ["14 Salah Salem Road"], 1, ["Nasr City"]),
    ("Flat 3, Floor 2, 9 Mohandessin Street", ["Flat 3", "Mohandessin"], 1, []),
    ("العنوان برج الفردوس الدور الخامس شقة 21", ["الفردوس", "الخامس", "21"], 1, []),
    ("حي الزمالك شارع 26 يوليو", ["الزمالك"], 1, []),
    ("ص.ب 1234 الرياض", ["1234"], 1, ["الرياض"]),
    ("اسـمـي كَريم نَبيل", ["كَريم", "نَبيل"], 1, []),
    # --- must not redact
    ("مدير مبيعات في شركة اتصالات مصر", [], 0, ["مدير مبيعات", "اتصالات مصر"]),
    ("Project Manager at Careem, Dubai, 2020-2023", [], 0, ["Project Manager", "Careem", "Dubai"]),
    ("نبحث عن محاسب لديه خبرة 3 سنوات في الرياض", [], 0, ["محاسب", "الرياض"]),
    ("The role requires strong communication and a Bachelor degree", [], 0, ["communication", "Bachelor"]),
    ("درست في جامعة عين شمس كلية الهندسة", [], 0, ["جامعة عين شمس"]),
    ("أبو ظبي الإمارات مقر الشركة الرئيسي", [], 0, ["أبو ظبي"]),
    ("تعمل في منطقة العمل الرئيسية للشركة", [], 0, ["منطقة العمل الرئيسية"]),
    ("Responsibilities: manage a team, report to the Head of Sales", [], 0, ["Head of Sales", "manage a team"]),
    ("هل تريد المتابعة أم لا؟", [], 0, ["أم لا"]),
    ("Skills: Excel, SQL, Power BI. Languages: Arabic, English", [], 0, ["Excel", "Power BI"]),
    ("يعمل في المنطقة الصناعية بالعاشر من رمضان", [], 0, ["المنطقة الصناعية"]),
]

MARKERS = ("[NAME]", "[ADDRESS]")


def _count(s):
    return sum(s.count(m) for m in MARKERS)


def _measure(cases):
    tp = produced = gone_ok = gone_all = keep_ok = keep_all = 0
    failures = []
    for text, gone, expected_markers, keep in cases:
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
            keep_all += 1
            if k in out:
                keep_ok += 1
            else:
                failures.append(("over-redacted", text, k))
    precision = tp / produced if produced else 1.0
    return precision, keep_ok / keep_all, gone_ok / gone_all, failures


def test_case_set_sizes():
    assert len(CASES) >= 30
    assert len(HELD_OUT) >= 15


def test_precision_recall_thresholds():
    precision, keep, recall, failures = _measure(CASES)
    print(f"AI-11 tuned set lines={len(CASES)} precision={precision:.3f} keep_rate={keep:.3f} recall={recall:.3f}")
    for f in failures:
        print("  ", f)
    assert precision >= MIN_PRECISION, failures
    assert keep >= MIN_KEEP, failures
    assert recall >= MIN_RECALL, failures


def test_held_out_precision_recall():
    precision, keep, recall, failures = _measure(HELD_OUT)
    print(f"AI-11 held-out set lines={len(HELD_OUT)} precision={precision:.3f} keep_rate={keep:.3f} recall={recall:.3f}")
    for f in failures:
        print("  held-out", f)
    assert precision >= HELD_MIN_PRECISION, failures
    assert keep >= HELD_MIN_KEEP, failures
    assert recall >= HELD_MIN_RECALL, failures


def test_diacritics_and_tatweel_do_not_stop_a_match_and_text_outside_is_kept():
    out = pii.redact_pii("مرحبا. اسـمـي أَحْمَد عَلي، وأعمل مهندسا.", names_addresses=True)
    assert "[NAME]" in out and "أَحْمَد" not in out and "عَلي" not in out
    assert out.startswith("مرحبا. ") and out.endswith("، وأعمل مهندسا.")
    out = pii.redact_pii("شَارِع التحرير رَقم 5", names_addresses=True)
    assert out == "[ADDRESS]"


def test_bint_takes_four_tokens_and_ibn_takes_three():
    out = pii.redact_pii("بنت محمد أحمد علي حسن تقدمت", names_addresses=True)
    assert out == "[NAME] تقدمت"  # issue 188: the fourth token after بنت used to stay visible
    out = pii.redact_pii("بنت محمد أحمد علي حسن إبراهيم تقدمت", names_addresses=True)
    assert "إبراهيم" in out and "حسن" not in out  # a fifth token is left


def test_bint_before_a_common_noun_is_left_alone():
    for plain in ("بنت الجيران", "هذه بنت الحارة", "بنت تعمل في الشركة"):
        assert pii.redact_pii(plain, names_addresses=True) == plain


def test_english_honorific_masks_a_single_first_name():
    assert pii.redact_pii("Please call Dr. Hana tomorrow", names_addresses=True) == "Please call Dr. [NAME] tomorrow"
    assert pii.redact_pii("Ask Eng. Omar Khaled about it", names_addresses=True) == "Ask Eng. [NAME] about it"
    assert pii.redact_pii("Mrs Salma", names_addresses=True) == "Mrs [NAME]"


def test_english_honorific_masks_the_whole_name_shape():
    cases = {
        "Dr. Al-Rashid Hassan will call": "Dr. [NAME] will call",
        "Dr. McDonald will call": "Dr. [NAME] will call",
        "Dr. O'Brien will call": "Dr. [NAME] will call",
        "Dr. José will call": "Dr. [NAME] will call",
        "Dr. Hana Thanks for the call": "Dr. [NAME] Thanks for the call",
        "Arabic and Eng. Literature degree": "Arabic and Eng. Literature degree",
        "Ms Office skills required": "Ms Office skills required",
        "Dr.Hana called": "Dr. [NAME] called",
        "Dr. Hana Ibrahim Hospital Cairo": "Dr. [NAME] Hospital Cairo",
        "Dr. Hana Senior Lecturer": "Dr. [NAME] Senior Lecturer",
        "Eng. SQL Developer wanted": "Eng. SQL Developer wanted",
        "Dr. Hana CEO of the clinic": "Dr. [NAME] CEO of the clinic",
        "Dr. Hana PhD in physics": "Dr. [NAME] PhD in physics",
        "Ms Word and Ms Excel": "Ms Word and Ms Excel",
    }
    for text, want in cases.items():
        assert pii.redact_pii(text, names_addresses=True) == want, text


def test_english_honorific_does_not_mask_job_words():
    for plain in ("Dr. of Engineering degree", "Prof. Software Engineer role", "Sir Manager"):
        assert "[NAME]" not in pii.redact_pii(plain, names_addresses=True), plain
    assert pii.redact_pii("Dr", names_addresses=True) == "Dr"


def test_kinship_takes_up_to_three_tokens_and_umm_needs_a_name():
    out = pii.redact_pii("ابن محمد أحمد علي حسن يعمل", names_addresses=True)
    assert "حسن" in out and "علي" not in out and "أحمد" not in out  # three tokens masked, the fourth is left
    assert pii.redact_pii("أم محمد", names_addresses=True) == "[NAME]"
    for plain in ("أم لا", "نعم أم لا", "أم الدنيا", "أم هذا"):
        assert pii.redact_pii(plain, names_addresses=True) == plain


def test_weak_area_words_need_a_name_or_number():
    for plain in ("منطقة العمل الرئيسية", "حي على الفلاح", "مجمع في الوظيفة", "ميدان العمل"):
        assert pii.redact_pii(plain, names_addresses=True) == plain
    assert pii.redact_pii("ميدان 5", names_addresses=True) == "[ADDRESS]"
    assert pii.redact_pii("حي المعادي", names_addresses=True) == "[ADDRESS]"


def test_name_cues_off_masks_only_known_names():
    text = "اسمي راشد. Name: Rashid. Ahmed Ali asked."
    assert pii.redact_pii(text, names_addresses=True, name_cues=False) == text
    assert pii.redact_pii(text, names_addresses=True, known_names=["Ahmed Ali"], name_cues=False).endswith(
        "[NAME] asked.")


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

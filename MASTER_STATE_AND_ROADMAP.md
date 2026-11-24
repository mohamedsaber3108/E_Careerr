# E-Career — MASTER STATE & ROADMAP (Verified Ground Truth)
**تاريخ الفحص:** 28 أغسطس 2026 | **المصدر:** فحص كود فعلي مباشر + 5 subagents تدقيق متوازية على `M:\job already web for jobs\E-Career`
**المبدأ:** كل سطر هنا مُتحقق منه بالكود الفعلي أو بأمر تنفيذي حقيقي — مش من ملفات `.md` (اللي ثبت إنها متناقضة مع نفسها بشكل كبير).

---

## 🔴 0. أمان — فعل فوري مطلوب، مؤكد بالفحص المباشر الآن

**المفتاح `AKIAYK...TGPY` المُسرَّب من بداية هذا الـ session لسه موجود حرفيًا وحي في `backend/.env` على القرص.** فحصت الملف بنفسي:
```
AWS_ACCESS_KEY_ID=AKIAYK...TGPY
AWS_SECRET_ACCESS_KEY=c+78qqPJRhTO+fOT8Ep6V+f8c4y7w/jroqpBP+i3
```
✅ الخبر الطيب: `backend/.env` **غير متتبّع بـ git** (`.gitignore` صحيح) — مفيش تسريب جديد في هذا الريبو، و `.env.example` بقى فعليًا نظيف (placeholders فقط).
🔴 الخبر السيء: طالما المفتاح ده لسه في الملف، فيه احتمال كبير إنه **لسه فعّال في AWS ولم يُدوَّر حتى الآن**. هذا أعلى أولوية مطلقة — أعلى من أي بند تقني في هذا التقرير.

**كمان اكتُشف** (من تدقيق الوثائق): سكريبت `EXECUTE_PHASE3.sh` وملف `FINAL_IMPLEMENTATION_PLAN.md` القدامى كانوا فيهم إشارات لنفس المفتاح المُسرَّب (كـ placeholder دلوقتي، تم تنظيفهم) — تاريخ هذا التسريب موثق فعليًا كـ incident في وثائق المشروع نفسها (`FINAL_IMPLEMENTATION_PLAN.md` بند P0) **لكن لا يوجد أي وثيقة تالية تؤكد إن التدوير الفعلي حصل**. تحقق دلوقتي:
1. AWS IAM Console → المستخدم بتاع المفتاح `AKIAYK...TGPY` → **عطّله/حذفه فورًا** → أنشئ مفتاح جديد.
2. فحص CloudTrail / Billing لأي نشاط غريب من تاريخ التسريب (commit `fa11a2f`) لحد النهارده.
3. ضع المفتاح الجديد في `backend/.env` (مش في أي ملف .md أو .sh تاني).
4. **بعد التدوير**: افحص `git log --all -S "AKIA<old-key>"` (زي ما عملت هنا) للتأكد إن المفتاح مش موجود في أي commit — لو موجود، `git filter-repo` + force-push.

---

## 1. الحقيقة الكاملة: إيه اللي مُصحَّح فعليًا، إيه المصحَّح جزئيًا، إيه المش مصحَّح

الوثائق (~110 ملف .md) بتتناقض مع نفسها بشكل صادم — أمثلة موثقة من الفحص:
- في **نفس اليوم** (1 أغسطس): تقرير بيقول Architecture 8.7/10، تقرير تاني بيقول 6.65/10 و"48% إنتاجية جاهزية - DO NOT PRODUCE YET".
- في **أسبوع واحد** (7-8 أغسطس): تقرير بيقول "Interviews app غير موجود نهائيًا" ← يتبعه بعد 24 ساعة تقرير "100% MVP-ready بصوت وكود شغالين" — بدون أي دليل تشغيل حقيقي بينهم.
- ESCO/O*NET: زُعم استيراد 13,939 مهارة (6 أغسطس) لكن الفحص الفعلي بعدها بيومين لقى 20-245 مهارة فقط.
- Qdrant: زُعم "100% Complete" في نفس اليوم اللي فحص مستقل لقى فيه إن embedding لم يُنفَّذ أصلاً (401 auth errors مستمرة).

**القرار: هذا التقرير هو المصدر الوحيد المعتمد من الآن فصاعدًا.** كل تقرير `.md` سابق يُعتبر أرشيف تاريخي فقط.

### ✅ مُصحَّح فعليًا ومؤكد (VERIFIED-FIXED)
| البند | الدليل |
|---|---|
| Migrations لـ career/skills/events/verification | موجودة فعليًا وكاملة (الفحص الأول كان على نسخة قديمة/مختلفة) |
| SSRF الأساسي (`url_resolver.py`, `redirect_resolver.py`) | `apps/core/safe_fetch.py` تنفيذ حقيقي وقوي: IP validation + DNS-rebinding protection + TLS verification + per-hop redirect checks |
| CV upload temp file | UUID-based، تم إصلاحه فعليًا |
| Dead dependencies (apache-age-python, pytesseract, PyPDF2) | محذوفين فعليًا من requirements، easyocr يغطي OCR بدلاً منهم |
| Skills Graph (Apache AGE) | تم استبداله بالكامل بـ recursive CTEs — **صفر** إشارات AGE/Cypher متبقية |
| Source Registry | موديل `Source` في `apps/jobs/models.py` حقيقي بحقول معادلة (is_active, last_run_status, error_count) |

### ⚠️ مُصحَّح جزئيًا فقط (PARTIALLY-FIXED) — يحتاج إتمام
| البند | الفجوة المتبقية |
|---|---|
| **SSRF** | الحماية الأساسية قوية، لكن فيه سطح تعرّض أوسع من المتوقع: `apps/verification/tasks.py` (3 مواقع)، `apps/employers/domain_verification.py`، **`apps/verification/stages/freshness_checker.py` بيستخدم `verify=False` صريح (تعطيل TLS + بدون SSRF check)**، `apps/intelligence/crawl4ai_extractor.py`, `adaptive_scraper.py`، و `common_crawl.py` (نفس الفجوة الأصلية لسه موجودة). |
| **AI Layer** | الـ shim (`ai/bedrock.py` → `apps.intelligence`) شغال فعليًا وليس عاطل. لكن **15 ملف** (مش 9 كما ظننا) لسه بيستوردوا من مسارين قديمين مختلفين (`ai.bedrock` و `apps.ai.bedrock`). **الأخطر**: منطق أعمال حقيقي مهم (`parse_cv`, `calculate_match_score`, `generate_interview_questions`, `rank_candidates_for_job`) موجود **فقط** في الـ shim القديم ولم يُرحَّل فعليًا لـ `apps.intelligence` — حذف الـ shim دلوقتي سيكسر هذه الميزات فورًا. |
| **Profile Consolidation** | `min_match_score` **لم يُرحَّل نهائيًا** (مش حتى بمقياس غلط) — الـ migration 0004 تجاهله بالكامل، يعني أي عتبة تنبيه مخصصة للمستخدمين القدامى ضاعت بصمت. `UserProfile` القديم لسه موديل حي كامل بجدوله الخاص (غير محذوف)، لكن كل الكود الحالي بيمر عبر alias (`UserProfile = CareerProfile` في `apps/profiles/models.py`) — يعني "الجراف الواحد" **مضمون بالعادة (convention) فقط، مش ببنية تمنع الانحراف مستقبلًا**. |
| **Vector Store Consolidation** | `apps/vectors/service.py` فعليًا بيستخدم pgvector فقط كـ default — ده كويس. لكن **`docker-compose.yml` لسه بيشغّل Qdrant كـ dependency مطلوب**، وفيه كمان `apps/search/embeddings.py` (Qdrant-backed تاني) و `apps/search/qdrant_plugin.py` (كود ميت). وأخطر من كل ده: **`apps/career/services.py` كامل كود ميت/معطوب** — بينادي على كلاس `QdrantService` **غير موجود في الكود نهائيًا** (هيرمي `NameError` فورًا لو استُخدم). |
| **Notifications** | الموديلات والـ CRUD API كاملة وحقيقية، لكن **صفر آلية إرسال فعلية** — لا email، لا websocket push، لا Celery task. الـ app ده inbox بيانات بس، مش نظام إشعارات حقيقي. |
| **Assessment** | تصحيح تلقائي حقيقي للـ multiple-choice، لكن تصحيح أسئلة الكود **placeholder ثابت** (بيعتبر كل إجابة صحيحة دايمًا)، والتحليل "بالذكاء الاصطناعي" نص جاهز ثابت مش استدعاء AI حقيقي. |
| **Salary** | حسابات percentile/benchmark حقيقية وصحيحة رياضيًا، لكن "نصائح التفاوض بالذكاء الاصطناعي" نصوص ثابتة (لا استدعاء Bedrock)، ومفيش كود لتعبئة بيانات السوق (`MarketRate`) من مصدر حقيقي. |

### ❌ مش مُصحَّح على الإطلاق (NOT-FIXED)
| البند | الحقيقة |
|---|---|
| **Search Duplicates** | **أسوأ من "تكرار" — دول تطبيقان منفصلان تمامًا تفرّعا عن بعض**: `services.py`/`postgres_plugin.py`/`typesense_plugin.py` (الجذر) يُستخدم من `views.py`, `tasks.py`, `signals.py`. بينما `service.py`/`plugins/postgres_plugin.py`/`plugins/typesense_plugin.py` يُستخدم من `apps/intelligence/agent.py` و `apps/intelligence/tools.py`. **الاثنان حيّان وشغالان فعليًا في نفس الوقت** بمنطق trust-score مختلف بينهم — يعني الـ API العام والـ AI agent ممكن يرجعوا نتايج بحث مختلفة لنفس الاستعلام. لا شيء قابل للحذف بأمان بدون توحيد المنطق أولاً. |
| **Talent Pool (Frontend)** | الـ backend مكتمل تمامًا (`TalentPool`, `TalentPoolCandidate`, 3 ViewSets مسجّلة). **صفر واجهة أمامية** — بحث شامل في `frontend/src` عن "TalentPool" رجّع صفر نتيجة. الميزة موجودة كـ API فقط، مش قابلة للاستخدام من أي مستخدم حقيقي. |
| **Dynamic Application Forms (Frontend)** | لا يوجد مكتبة form-builder (formio/react-formio/SurveyJS) في `package.json`. المكوّن الوحيد الموجود (`DynamicFormFields.tsx`) **كود ميت تمامًا** — غير مستورد في أي مكان، لا في صفحة التقديم للمتقدم، ولا في `JobPostingForm.tsx` لصاحب العمل. الميزة غير موجودة عمليًا من أي جهة. |
| **Interview Voice Mode** | الكود الخلفي **حقيقي وليس placeholder** (`voice_service.py` فيه AWS Polly + Transcribe حقيقيين فعليًا)، لكنه **معزول تمامًا (orphaned)**: لا `views.py` يستدعيه، لا `urls.py` يوجّه إليه، **ولا يوجد أي Django Channels Consumer للصوت في الكود كله** (المستمع الوحيد هو لـ Rashid chat، غير علاقة). ميزة حقيقية الكود لكنها ميتة تمامًا في التطبيق الفعلي. |

### 🆕 اكتشافات جديدة خطيرة (لم تكن معروفة قبل هذا الفحص)
1. **`freshness_checker.py`**: `verify=False` صريح — أخطر من الفجوة الأصلية لأنه تعطيل SSL كامل + بدون فحص SSRF على روابط وظائف حقيقية.
2. **`apps/career/services.py`**: كود كامل معطوب (`NameError` مضمون عند التشغيل) — لحسن الحظ غير مستخدم من أي مكان حاليًا لكنه must-delete.
3. **مسارين مختلفين لعميل API في الفرونت إند**: `services/client.ts` (فيه `/api/v1` prefix صحيح) مقابل `services/api.ts` (بدونه) — هذا سبب جذري لباجّات حقيقية:
   - **صفحة Recommendations**: الميزة حقيقية بالكامل (UI + backend)، لكن الطلب بيروح لمسار غلط وهيرجع 404 فعليًا للمستخدم.
   - **`CareerDashboard.tsx`** (المسار المُفعَّل فعليًا `/app/career`): بيانات مزيّفة صريحة ("72" ثابت، "// Mock profile completeness" في تعليق الكود) — بينما `TalentScore.tsx` (**غير مربوط بأي route!**) هو النسخة الحقيقية الأفضل الشغالة بالكامل مع API حقيقي.
   - **`Notifications.tsx`**: `mockNotifications: Notification[] = []` — مصفوفة ثابتة فاضية دايمًا، صفر استدعاء API.
4. **صفحات مبنية بالكامل لكن غير مربوطة بالـ router (orphaned)**: `TalentScore.tsx` (أفضل من النسخة المُفعَّلة!)، `ProfilePage.tsx` (نسخة أحدث من `Profile.tsx` المُفعَّلة)، `SavedJobs.tsx`.
5. **كل صفحات صاحب العمل (Employer) مكسورة داخليًا**: كل `navigate()`/`<Link>` بداخلها بيوجّه لمسارات بدون `/app` prefix (مثل `/employer/register`) بينما الـ routes الحقيقية مسجّلة تحت `/app/employer/register` — أي ضغطة داخل تدفق صاحب العمل بترجع 404.
6. **`ActivityLog`**: الواجهة والـ API الخاصة به مبنية بالكامل لكن `ActivityLog.objects.create()` **صفر نقطة استدعاء في الكود كله** — سجل تدقيق موجود شكليًا لكنه فاضي دايمًا وهيبقى فاضي.
7. **`PrometheusMetrics` bug حقيقي**: يعاد إنشاء الكلاس في كل استدعاء، يعني العدّادات **لا يمكن أن تتراكم فعليًا أبدًا** — مقاييس مراقبة معطوبة بنيويًا.
8. **نظامان تحليلات متوازيان**: `apps.events.EventLog` (المستخدم فعليًا من `recommendation_service.py` كإشارة CF حقيقية) مقابل `apps.analytics` (JobView/JobClick/SearchLog منفصلين تمامًا) — بيانات مجزّأة بين اثنين مصدرين للحقيقة.
9. **صفحة `analytics/views_dashboard.py`**: مبنية بالكامل، غير موصولة لأي `urls.py` — orphaned.

---

## 2. تقييم النضج حسب المحور (من 5)

| المحور | التقييم | أهم إصلاح واحد ذو أثر أكبر |
|---|---|---|
| **Admin Control Center** | 2/5 (~6 من 18 قدرة مُعلنة حقيقية فعليًا) | ربط `ActivityLog.objects.create()` بالإجراءات الجماعية الموجودة فعلاً في الأدمن (ban/approve/reject) |
| **Observability** | 3/5 (structlog + Sentry حقيقيان وشغالان) | تصحيح `health_check()` ليعكس حالة فعلية بدل إرجاع 200/"healthy" دايمًا بغض النظر عن الحالة الحقيقية |
| **Security** | 3/5 (throttling/CORS/CSRF/upload-validation حقيقية وقوية) | إضافة فحص فيروسات حقيقي (ClamAV أو GuardDuty) لملفات الـCV المرفوعة — الفجوة الأمنية الوحيدة القابلة للاستغلال فعليًا المتبقية |
| **Analytics/Events** | 2/5 (EventLog حقيقي ومُستخدم فعليًا كإشارة CF، لكن نصف المنطق حوله ميت) | توحيد على `EventLog` كمصدر وحيد للحقيقة + تفعيل الـ Celery Beat entries الناقصة للتجميع اليومي |

---

## 3. حالة الـ 6 Apps الجديدة (لم تكن موجودة في الفحص السابق)

| App | الحكم | التفاصيل |
|---|---|---|
| **monitoring** | ✅ **FULLY FUNCTIONAL** | حساب تكلفة AI حقيقي ومفصّل (تسعير Bedrock الحقيقي per-token، تجميع حقيقي من قاعدة البيانات، اتجاهات 31 يوم) |
| **resume** (CV Builder) | ⚠️ PARTIALLY FUNCTIONAL | الفرونت إند (`ResumeBuilder.tsx`) **حقيقي وممتاز فعليًا** — split-pane، auto-save، live preview. لكن PDF export سيرفر-سايد فقط عبر `xhtml2pdf` **غير مضاف في requirements.txt** (كود فيه fallback صريح "not installed"). فقط قالب واحد من 4 مُعلنة موجود فعليًا على القرص. لا يوجد version history حقيقي. |
| **interviews** | ⚠️ PARTIALLY FUNCTIONAL | النص (text mode) **حقيقي وموصول بالكامل**. الصوت والكود (`voice_service.py`, `coding_service.py`) كود حقيقي (Polly/Transcribe/Judge0 فعليين) لكن **معزول تمامًا — غير موصول بأي route**. |
| **salary** | ⚠️ PARTIALLY FUNCTIONAL | حسابات benchmark حقيقية، توصيات AI نصوص ثابتة، بلا مصدر بيانات حقيقي لتعبئة السوق |
| **assessment** | ⚠️ PARTIALLY FUNCTIONAL | تصحيح MC حقيقي، تصحيح الكود placeholder دايمًا صحيح |
| **notifications** | ⚠️ PARTIALLY FUNCTIONAL | CRUD كامل، **صفر آلية إرسال فعلية** |

---

## 4. حالة الفرونت إند (تقييم شامل)

**تقدير عام محقَّق**: تقريبًا **55-65%** من الصفحات المُفعَّلة (routed) مربوطة فعليًا وبشكل صحيح بـ backend حقيقي.

من بين 4 الميزات الرئيسية المُعلنة في العمل الأخير:
- ✅ **Interview (نص)**: حقيقي وموصول بالكامل من طرف لطرف.
- ⚠️ **Recommendations**: حقيقي بالكامل (تصميم + backend) لكن **مكسور فعليًا حاليًا** بسبب bug في مسار الـ API (404 مضمون).
- ❌ **Talent Pool**: Backend كامل، Frontend صفر تمامًا.
- ❌ **Dynamic Forms**: لا builder UI، لا renderer فعّال — كود ميت فقط.

---

## 5. خطة الأولويات الموحدة النهائية

### 🔴 حرج — الآن فورًا
1. **تدوير مفتاح AWS `AKIAYK...TGPY`** — لسه حي على القرص، لم يُدوَّر بدليل الفحص المباشر.
2. **إصلاح `freshness_checker.py`**: إزالة `verify=False` وتوجيهه عبر `safe_fetch`.
3. **حذف `apps/career/services.py`**: كود معطوب مضمون (`QdrantService` غير موجود) — يجب حذفه أو إصلاحه فورًا كخطوة تنظيف صفرية التكلفة.
4. **إصلاح مسار API في الفرونت إند**: توحيد `services/api.ts` و `services/client.ts` على نفس الـ base URL (`/api/v1`) — إصلاح سطر واحد يصلح Recommendations فورًا.

### 🟠 عالي — قبل أي فيتشر جديد
5. تعميم `safe_fetch` على باقي المواقع المكشوفة: `verification/tasks.py`, `employers/domain_verification.py`, `intelligence/crawl4ai_extractor.py`, `adaptive_scraper.py`, `common_crawl.py`.
6. ترحيل منطق الأعمال الحقيقي (`parse_cv`, `calculate_match_score`, `generate_interview_questions`, `rank_candidates_for_job`) من الـ shim القديم إلى `apps.intelligence` فعليًا — بدون ده، حذف الـ shim = كسر الميزات.
7. توحيد الـ 15 ملف على مسار استيراد واحد بعد الترحيل.
8. ترحيل `min_match_score` الفائت من `UserProfile` القديم (بيانات المستخدمين القدامى لسه في الجدول القديم، مش ضائعة تمامًا — يمكن كتابة migration تصحيحية).
9. توحيد `apps/search`: قرار واحد — أي تطبيق (Typesense hierarchy) يبقى، ودمج منطق الـ trust-score فيه، وحذف الآخر بعد نقل أي مستخدمين له (`apps/intelligence/agent.py`, `tools.py`).
10. حذف Qdrant من `docker-compose.yml` فعليًا + حذف `apps/search/embeddings.py`, `apps/search/qdrant_plugin.py`, `apps/vectors/plugins/qdrant_plugin.py`.
11. ربط الصفحات الأفضل الموجودة orphaned بدل المُفعَّل الأضعف: استبدال `CareerDashboard.tsx` (mock) بـ `TalentScore.tsx` (حقيقي)، واستبدال `Profile.tsx` بـ `ProfilePage.tsx`، وربط `SavedJobs.tsx`.
12. تصحيح روابط `navigate()`/`<Link>` الداخلية في صفحات Employer (إضافة `/app` prefix).
13. ربط `ActivityLog.objects.create()` بالإجراءات الجماعية الموجودة في الأدمن.
14. إصلاح `health_check()` ليفحص حالة حقيقية (DB/Redis/Celery) بدل إرجاع "healthy" دايمًا.
15. إصلاح bug `PrometheusMetrics` (إنشاء instance واحد ثابت مش جديد كل استدعاء).

### 🟡 متوسط — بنية تحتية للفيتشرز
16. إضافة فحص فيروسات حقيقي (ClamAV أو GuardDuty) لرفع الـCV.
17. توحيد `apps.events.EventLog` كمصدر وحيد للتحليلات، توجيه كتابات `apps.analytics` من خلاله، تفعيل Celery Beat entries الناقصة للتجميع.
18. إضافة `xhtml2pdf` فعليًا لـ `requirements.txt` وبناء القوالب الـ3 الناقصة (professional/creative/minimalist)، أو حذف الخيارات المُعلنة غير الموجودة.
19. أرشفة ~100 ملف .md قديم في `docs/archive/` — الاحتفاظ بـ 5 وثائق فقط كمرجع نشط (مذكورين في تقرير التوثيق).

### 🟢 بعد كل ده — إكمال الفيتشرز الناقصة فعليًا
20. **Talent Pool**: بناء الفرونت إند من الصفر (الـ backend جاهز بالفعل).
21. **Dynamic Forms**: تبني `formio.js`/`react-formio` (MIT) فعليًا — لا يوجد أي بداية حالية.
22. **Interview Voice**: بناء route + view + Django Channels consumer يربط `voice_service.py` الموجود فعليًا بالتطبيق — الكود الصعب (Polly/Transcribe) جاهز، الناقص هو التوصيل فقط.
23. **Notifications delivery**: بناء آلية إرسال حقيقية (email على الأقل، ثم websocket push).
24. **Assessment coding grading**: ربط Judge0 (موجود فعليًا في `coding_service.py` لـ interviews — نفس المكتبة) بتصحيح أسئلة الكود بدل الـ placeholder.

---
*تقرير مُولّد من فحص كود مباشر + 5 subagents تدقيق متوازية على الريبو الحقيقي `M:\job already web for jobs\E-Career`، بديل كامل للتقارير السابقة المتناقضة.*

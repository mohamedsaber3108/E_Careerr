# Store listing: E-Career Autofill

For the Chrome Web Store and Edge Add-ons. The owner pastes the text below into each store's form and adds the store
URL to the site as `VITE_EXTENSION_INSTALL_URL` once the listing is live. Text was written from the code in this folder
(`manifest.json`, `background.js`, the `content-*.js` files); recheck it when those change.

Build the package with `node build.mjs` (see the top of that file). It writes `ecareer-extension-<version>.zip`.

## Name
E-Career Autofill

## Short description (store limit 132 characters)

EN (114): Pre-fill job application forms on supported employer sites from your E-Career profile. You always submit yourself.

AR: املأ نماذج التقديم في مواقع أصحاب العمل المدعومة من ملفك على E-Career. أنت من يرسل الطلب دائماً.

## Long description

EN:

E-Career Autofill saves time when you apply for a job that E-Career sent you to. It fills the basic fields of the
application form from your E-Career profile, shows where to attach your CV, and tells E-Career when you have
submitted, so the application appears in your tracker.

What it does
- Fills name, email, phone, location, LinkedIn and portfolio links, current role and company, only where your profile has a value and the field is empty.
- Works on the application pages of Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Teamtailor, Recruitee, Workday and iCIMS.
- Shows a short note next to the CV upload so you attach your CV yourself.
- When the site shows its "application submitted" page, tells E-Career that you applied there, so it is tracked as confirmed.

What it never does
- It never submits a form, never clicks for you, never answers questions, never uploads files, and never touches login, password, captcha or consent boxes.
- It never reads what you typed in a form. It reads only the page address and the headings of the confirmation page.
- It does not run on other websites, and it does not track your browsing.

Connect it from Settings on E-Career with one click. You can revoke access there at any time.

AR:

تساعدك إضافة E-Career Autofill على توفير الوقت عندما تقدّم على وظيفة وجّهك إليها E-Career. تملأ الحقول الأساسية في نموذج التقديم من ملفك على E-Career، وتُظهر لك مكان إرفاق سيرتك الذاتية، وتُخبر E-Career عندما ترسل طلبك ليظهر في متابعة طلباتك.

ماذا تفعل
- تملأ الاسم والبريد الإلكتروني والهاتف والموقع وروابط LinkedIn والأعمال والمنصب والشركة الحالية، فقط عند وجود قيمة في ملفك وكون الحقل فارغاً.
- تعمل على صفحات التقديم في Greenhouse وLever وAshby وWorkable وSmartRecruiters وTeamtailor وRecruitee وWorkday وiCIMS.
- تُظهر ملاحظة بجانب حقل رفع السيرة الذاتية لتُرفقها بنفسك.
- عندما يعرض الموقع صفحة «تم إرسال الطلب» تُخبر E-Career أنك قدّمت هناك ليُسجَّل الطلب مؤكداً.

ماذا لا تفعل أبداً
- لا ترسل نموذجاً ولا تضغط نيابةً عنك ولا تجيب عن الأسئلة ولا ترفع ملفات ولا تلمس حقول تسجيل الدخول أو كلمات المرور أو الكابتشا أو الموافقات.
- لا تقرأ ما كتبته في النموذج. تقرأ فقط عنوان الصفحة وعناوين صفحة التأكيد.
- لا تعمل على مواقع أخرى ولا تتتبع تصفحك.

اربطها من الإعدادات في E-Career بنقرة واحدة، ويمكنك إلغاء الصلاحية من هناك في أي وقت.

## Single purpose (store field)
Fill the application form of a job the user chose on E-Career, from the user's E-Career profile, and tell E-Career when the
user has submitted that application.

## Permission justifications

| Permission or host | Why it is needed |
|---|---|
| `storage` | Keeps the E-Career access key in `chrome.storage.local` so the user stays connected. Nothing else is stored. |
| Host `https://jobs.usamif.com/*` | The only server the extension talks to: it fetches the user's profile, exchanges the one-time connect code, and tells E-Career an application was submitted. |
| Content script on the application pages of Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Teamtailor, Recruitee, Workday and iCIMS | Fills the empty text fields of the application form and puts a note beside the CV upload. Runs only on the application page patterns listed in `manifest.json`. |
| Content script on those same ATS hosts, whole site | Recognises the "application submitted" page (its address and headings) and sends the page host and path (no query string) to E-Career. Needed because that page has its own address. It reads no form values. |
| Content script on `https://jobs.usamif.com/*` | Lets E-Career's Settings page see that the extension is installed and connect it. It sets one attribute and relays three messages from the site's own page. |

Not requested: tabs, history, cookies, webRequest, scripting, all-URLs, native messaging, remote code.

## Data use disclosure (what the code really does)

| Item | Detail |
|---|---|
| Data the extension receives | The signed-in user's E-Career profile, read from `https://jobs.usamif.com/api/v1`: name, email, current role and company, location, portfolio link, and phone and LinkedIn link when the profile has them (the response also carries skills, education and languages, which the extension does not use). It is held in memory while the form is filled and is not saved by the extension. |
| Data the extension sends | (1) The E-Career access key, in the request header, to `jobs.usamif.com` only. (2) A one-time connect code, once, when the user presses Connect. (3) The host name and path of the employer page (for example `boards.greenhouse.io` and `/acme/jobs/1/confirmation`, without any query string) when the "application submitted" page is shown. Nothing typed into a form, no files, no page text, no browsing history. |
| Data stored on the device | The access key, in `chrome.storage.local`. Removed when the user disconnects or revokes access. |
| Sale or sharing | No data is sold, shared with third parties, used for advertising, or used to judge creditworthiness. |
| Remote code | None. All code is in the package. |
| Encryption | All requests use HTTPS. |
| User control | Connect and Revoke on the E-Career Settings page; Disconnect in the extension popup; uninstalling removes the stored key. |

Store data-use form answers: "Personally identifiable information" and "Website content" collected = yes
(profile read from E-Career; page host and path sent). "Authentication information" = yes (the access key). All other
categories = no. The three certifications (no sale, no unrelated use, no creditworthiness use) = yes.

## Privacy policy URL
`https://jobs.usamif.com/legal/privacy`

The policy page must mention the extension: what it reads, what it sends, and how to revoke it. If it does not yet,
add a short "Browser extension" section before submitting (owner or legal).

## Screenshots to take (1280x800, PNG, no personal data; use a test account)
1. Settings page, "Browser extension" card showing Connected.
2. Apply review dialog on a job (CV choice, draft cover letter, "the extension will pre-fill").
3. A Greenhouse application form after pre-fill with the blue banner "fields pre-filled, review and submit manually".
4. The note beside the CV upload ("attach your CV here yourself").
5. The "application submitted" page with the green "application tracked" banner.
6. My Applications showing "Confirmed on the employer site".
7. Same pages in Arabic (RTL), at least screenshots 1 and 6.
Small promo tile 440x280 and marquee 1400x560 are optional.

## Store-side fields
- Category: Productivity (Chrome), Productivity (Edge).
- Language: English and Arabic.
- Support URL: `https://jobs.usamif.com/legal` (or a support email the owner chooses).
- Visibility: public, or unlisted for a first review.
- Edge Add-ons takes the same zip. Test the unpacked folder in Edge before submitting.

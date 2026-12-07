import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Mail, Building2, UserRound, LifeBuoy, Send, ArrowRight, ArrowLeft } from "lucide-react";
import { Layout } from "@/components/Layout";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useTheme } from "@/hooks/use-theme";
import { usePublicPageSeo } from "@/hooks/use-public-seo";
import { sendContactMessage, type ContactTopic } from "@/services/contact";

/**
 * Contact — the form posts to POST /api/v1/core/contact/ (validated and throttled on the server, mailed to support
 * and kept as a staff notification). If sending fails the visitor gets a mailto link with the same text, plus the
 * direct support address and the self-serve paths for each audience.
 */
const TOPIC_KEYS: ContactTopic[] = ["general", "quote", "support", "employers", "billing", "partnerships"];
const SUPPORT_EMAIL = "support@usamif.com";

export default function Contact() {
  const { lang, dir } = useTheme();
  const isAr = lang === "ar";
  const Arrow = dir === "rtl" ? ArrowLeft : ArrowRight;

  usePublicPageSeo("/contact");

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  // C-50 (CAR-011): /contact?topic=quote opens the form on "Request a quote".
  const [params] = useSearchParams();
  const topics = isAr
    ? ["استفسار عام", "طلب عرض سعر", "دعم فني", "أصحاب العمل والتوظيف", "الفوترة", "شراكات"]
    : ["General inquiry", "Request a quote", "Technical support", "Employers & hiring", "Billing", "Partnerships"];
  const [topicKey, setTopicKey] = useState<ContactTopic>(params.get("topic") === "quote" ? "quote" : "general");
  const topic = topics[TOPIC_KEYS.indexOf(topicKey)];
  const [message, setMessage] = useState("");
  const [website, setWebsite] = useState(""); // honeypot
  const [state, setState] = useState<"idle" | "sending" | "sent" | "invalid" | "throttled" | "unavailable">("idle");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string[]>>({});

  const mailto = () => {
    const subject = encodeURIComponent(`[USAM] ${topic}${name ? ` — ${name}` : ""}`);
    const body = encodeURIComponent(
      `${message}\n\n—\n${name}${email ? ` <${email}>` : ""}`.trim(),
    );
    return `mailto:${SUPPORT_EMAIL}?subject=${subject}&body=${body}`;
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setState("sending");
    setFieldErrors({});
    const res = await sendContactMessage({ name, email, topic: topicKey, message, locale: isAr ? "ar" : "en", website });
    if (res.ok) {
      setState("sent");
      setMessage("");
    } else if (res.kind === "invalid") {
      setFieldErrors(res.fields ?? {});
      setState("invalid");
    } else {
      setState(res.kind === "throttled" ? "throttled" : "unavailable");
    }
  };

  const channels = [
    {
      icon: UserRound,
      titleEn: "Job seekers", titleAr: "الباحثون عن عمل",
      descEn: "Questions about your profile, CV, matches or applications.",
      descAr: "أسئلة حول ملفك أو سيرتك أو المطابقات أو الطلبات.",
      to: "/for-individuals", ctaEn: "Explore individuals", ctaAr: "استكشف للأفراد",
    },
    {
      icon: Building2,
      titleEn: "Employers", titleAr: "أصحاب العمل",
      descEn: "Posting roles, sourcing talent, or setting up a company plan.",
      descAr: "نشر الوظائف أو البحث عن المواهب أو إعداد خطة شركة.",
      to: "/for-businesses", ctaEn: "Explore businesses", ctaAr: "استكشف للشركات",
    },
    {
      icon: LifeBuoy,
      titleEn: "Support", titleAr: "الدعم",
      descEn: "Account, billing or technical help from the USAM team.",
      descAr: "مساعدة في الحساب أو الفوترة أو المشكلات التقنية.",
      to: "/pricing", ctaEn: "See plans", ctaAr: "شاهد الباقات",
    },
  ];

  return (
    <Layout>
      <section className="chamber chamber-grid relative overflow-hidden text-primary-foreground">
        <div className="glow-blob" style={{ width: 340, height: 340, top: -120, insetInlineEnd: -80, background: "hsl(var(--secondary) / 0.28)" }} />
        <div className="container relative z-10 max-w-3xl py-16 text-center md:py-20">
          <span className="eyebrow-mono text-primary-foreground/70 mb-4 justify-center">
            <span className="signal-dot" /> {isAr ? "تواصل معنا" : "CONTACT US"}
          </span>
          <h1 className="text-display-serif mt-3 mb-4">{isAr ? "نحن هنا لمساعدتك" : "We're here to help"}</h1>
          <p className="text-body-lg opacity-80">
            {isAr
              ? "اختر المسار المناسب لك أو راسل فريقنا مباشرة."
              : "Pick the path that fits you, or message our team directly."}
          </p>
        </div>
      </section>

      <section className="section-y">
        <div className="container grid gap-10 lg:grid-cols-2">
          {/* Channels */}
          <div className="space-y-4">
            {channels.map((c) => (
              <div key={c.titleEn} className="card-premium flex items-start gap-4 p-6">
                <span className="icon-tile h-12 w-12 shrink-0"><c.icon className="h-6 w-6 text-primary" /></span>
                <div className="min-w-0">
                  <h2 className="text-heading-3 font-semibold mb-1">{isAr ? c.titleAr : c.titleEn}</h2>
                  <p className="text-body text-muted-foreground leading-relaxed">{isAr ? c.descAr : c.descEn}</p>
                  <Link to={c.to} className="mt-3 inline-flex items-center gap-1 text-caption font-medium text-primary link-underline">
                    {isAr ? c.ctaAr : c.ctaEn} <Arrow className="h-3.5 w-3.5" />
                  </Link>
                </div>
              </div>
            ))}
            <div className="card-premium flex items-center gap-3 p-6">
              <span className="icon-tile h-12 w-12 shrink-0"><Mail className="h-6 w-6 text-primary" /></span>
              <div>
                <p className="text-caption text-muted-foreground">{isAr ? "راسلنا مباشرة" : "Email us directly"}</p>
                <a href={`mailto:${SUPPORT_EMAIL}`} className="text-body font-semibold text-foreground link-underline">
                  {SUPPORT_EMAIL}
                </a>
              </div>
            </div>
          </div>

          {/* Form: sent to the server, see services/contact.ts */}
          <div className="card-premium p-6 md:p-8">
            <h2 className="text-heading-2 mb-1">{isAr ? "أرسل رسالة" : "Send a message"}</h2>
            <p className="text-body text-muted-foreground mb-6">
              {isAr ? "اكتب رسالتك وسنرد عليك عبر البريد الإلكتروني." : "Write your message and we will reply by email."}
            </p>
            {state === "sent" && (
              <p role="status" className="mb-4 rounded-md border border-primary/30 bg-primary/5 p-3 text-body">
                {isAr ? "وصلتنا رسالتك. سنرد عليك عبر البريد الإلكتروني." : "We received your message. We will reply by email."}
              </p>
            )}
            {(state === "throttled" || state === "unavailable") && (
              <p role="alert" className="mb-4 rounded-md border border-destructive/40 bg-destructive/5 p-3 text-body">
                {state === "throttled"
                  ? (isAr ? "أرسلت عدة رسائل في وقت قصير. حاول مرة أخرى لاحقاً أو راسلنا مباشرة." : "You sent several messages in a short time. Try again later, or email us directly.")
                  : (isAr ? "تعذر إرسال الرسالة الآن." : "We could not send your message right now.")}{" "}
                <a href={mailto()} className="font-medium underline">{isAr ? "افتح البريد برسالة جاهزة" : "Open your email app with this message"}</a>
              </p>
            )}
            <form onSubmit={submit} className="space-y-4" noValidate={false}>
              <div aria-hidden="true" style={{ position: "absolute", insetInlineStart: "-10000px", width: 1, height: 1, overflow: "hidden" }}>
                <label htmlFor="c-website">Website</label>
                <input id="c-website" name="website" tabIndex={-1} autoComplete="off" value={website} onChange={(e) => setWebsite(e.target.value)} />
              </div>
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <Label htmlFor="c-name">{isAr ? "الاسم" : "Name"}</Label>
                  <Input id="c-name" name="name" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} required minLength={2} maxLength={100} aria-invalid={!!fieldErrors.name} aria-describedby={fieldErrors.name ? "c-name-err" : undefined} className="mt-1" />
                  {fieldErrors.name && <p id="c-name-err" className="mt-1 text-caption text-destructive">{fieldErrors.name[0]}</p>}
                </div>
                <div>
                  <Label htmlFor="c-email">{isAr ? "البريد الإلكتروني" : "Email"}</Label>
                  <Input id="c-email" name="email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required maxLength={254} aria-invalid={!!fieldErrors.email} aria-describedby={fieldErrors.email ? "c-email-err" : undefined} className="mt-1" />
                  {fieldErrors.email && <p id="c-email-err" className="mt-1 text-caption text-destructive">{fieldErrors.email[0]}</p>}
                </div>
              </div>
              <div>
                <Label htmlFor="c-topic">{isAr ? "الموضوع" : "Topic"}</Label>
                <select
                  id="c-topic"
                  value={topicKey}
                  onChange={(e) => setTopicKey(e.target.value as ContactTopic)}
                  className="mt-1 h-10 w-full rounded-md border border-input bg-background px-3 text-body focus:outline-none focus:ring-2 focus:ring-ring"
                >
                  {topics.map((t, i) => (
                    <option key={TOPIC_KEYS[i]} value={TOPIC_KEYS[i]}>{t}</option>
                  ))}
                </select>
              </div>
              <div>
                <Label htmlFor="c-message">{isAr ? "الرسالة" : "Message"}</Label>
                <Textarea id="c-message" name="message" value={message} onChange={(e) => setMessage(e.target.value)} required minLength={10} maxLength={3000} rows={5} aria-invalid={!!fieldErrors.message} aria-describedby={fieldErrors.message ? "c-message-err" : undefined} className="mt-1" />
                {fieldErrors.message && <p id="c-message-err" className="mt-1 text-caption text-destructive">{fieldErrors.message[0]}</p>}
              </div>
              <Button type="submit" size="lg" disabled={state === "sending"} className="w-full gap-2 rounded-xl">
                <Send className="h-4 w-4 rtl:-scale-x-100" /> {state === "sending" ? (isAr ? "جارٍ الإرسال…" : "Sending…") : (isAr ? "إرسال" : "Send message")}
              </Button>
            </form>
          </div>
        </div>
      </section>
    </Layout>
  );
}

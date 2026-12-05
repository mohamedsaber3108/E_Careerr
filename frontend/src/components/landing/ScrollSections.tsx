import { useRef } from "react";
import { motion, useScroll, useTransform, type MotionValue } from "framer-motion";
import { Globe, Zap, Shield } from "lucide-react";
import { WatermarkBackground } from "@/components/WatermarkBackground";
import { ScrollReveal } from "@/components/motion";
import { CountUp } from "@/components/motion/CountUp";
import { UNKNOWN } from "@/lib/landing-stats";

/* ─── Stats Strip ─── */

interface StatItem {
  /** null while the number is not known: the card shows a dash, never 0. */
  n: number | null;
  suffix: string;
  label: string;
  /** Screen-reader text for the dash, e.g. "not available yet". */
  unknownLabel?: string;
}

export function StatsStrip({
  stats,
  reduced,
}: {
  stats: StatItem[];
  reduced: boolean | null;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const { scrollYProgress } = useScroll({
    target: ref,
    offset: ["start 0.9", "end 0.6"],
  });

  return (
    <section className="section-y" ref={ref}>
      <div className="container">
        <div className="chamber chamber-grid relative overflow-hidden rounded-[2rem] px-6 py-12 md:px-12 md:py-14">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-8 relative z-10">
            {stats.map((s, i) => (
              <StatCard key={s.label} stat={s} index={i} reduced={reduced} scrollProgress={scrollYProgress} />
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}

function StatCard({
  stat,
  index,
  reduced,
  scrollProgress,
}: {
  stat: StatItem;
  index: number;
  reduced: boolean | null;
  scrollProgress: MotionValue<number>;
}) {
  const start = index * 0.15;
  const end = start + 0.4;
  const underlineScale = useTransform(scrollProgress, [start, end], [0, 1]);

  return (
    <motion.div
      className="text-center"
      initial={reduced ? false : { opacity: 0, y: 20 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.3 }}
      transition={{ duration: 0.5, delay: index * 0.1, ease: [0, 0, 0.2, 1] }}
    >
      {stat.n === null ? (
        <span className="text-display font-mono-data text-primary-foreground">
          <span aria-hidden="true">{UNKNOWN}</span>
          <span className="sr-only">{stat.unknownLabel ?? "not available yet"}</span>
        </span>
      ) : (
        <CountUp
          target={stat.n}
          from={Math.floor(stat.n * 0.7)}
          suffix={stat.suffix}
          className="text-display font-mono-data text-primary-foreground"
          separator={false}
          duration={1400}
        />
      )}
      <p className="text-caption text-primary-foreground/70 mt-1 uppercase tracking-widest">{stat.label}</p>
      {/* Scroll-driven progress underline */}
      <div className="mx-auto mt-3 h-[2px] w-10 rounded-full bg-primary-foreground/20">
        <motion.div
          className="h-full rounded-full bg-secondary origin-left"
          style={{ scaleX: reduced ? 1 : underlineScale }}
        />
      </div>
    </motion.div>
  );
}

/* ─── Why USAM Section ─── */

export function WhyUsamSection({
  isAr,
  reduced,
}: {
  isAr: boolean;
  reduced: boolean | null;
}) {
  const items = [
    {
      icon: Globe,
      title: isAr ? "مصادر متعددة" : "Multiple Sources",
      desc: isAr
        ? "نجمع الوظائف من أفضل المنصات في منطقة الشرق الأوسط وشمال أفريقيا في مكان واحد"
        : "We aggregate from top platforms across MENA in one place",
    },
    {
      icon: Zap,
      title: isAr ? "بحث سريع" : "Lightning Fast",
      desc: isAr
        ? "فلاتر ذكية وبحث فوري للوصول لوظيفتك المثالية بأقل من 3 دقائق"
        : "Smart filters and instant search to find your ideal role in under 3 minutes",
    },
    {
      icon: Shield,
      title: isAr ? "موثوق وآمن" : "Trusted & Safe",
      desc: isAr
        ? "جميع الوظائف مرتبطة مباشرة بمصادرها الأصلية"
        : "All jobs link directly to their original source — no middleman",
    },
  ];

  return (
    <section className="relative overflow-hidden py-16">
      <WatermarkBackground variant="tilt" />
      <div className="container">
        <ScrollReveal>
          <div className="flex flex-col items-center text-center mb-12">
            <span className="eyebrow-mono mb-3">{isAr ? "لماذا نحن" : "WHY CHOOSE US"}</span>
            <h2 className="text-display-serif">{isAr ? "لماذا USAM؟" : "Why USAM?"}</h2>
            <p className="text-body-lg text-muted-foreground mt-3 max-w-md mx-auto">
              {isAr ? "نوفر لك الوقت والجهد في البحث عن عمل" : "We save you time and effort in your job search"}
            </p>
          </div>
        </ScrollReveal>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-6">
          {items.map((item, i) => (
            <motion.div
              key={item.title}
              initial={
                reduced
                  ? { opacity: 0 }
                  : {
                      opacity: 0,
                      y: 40 + i * 12,
                      x: (i - 1) * -20,
                      scale: 0.92,
                      rotate: (i - 1) * -2,
                    }
              }
              whileInView={{
                opacity: 1,
                y: 0,
                x: 0,
                scale: 1,
                rotate: 0,
              }}
              viewport={{ once: true, amount: 0.15 }}
              transition={{
                duration: reduced ? 0.01 : 0.55,
                delay: reduced ? 0 : i * 0.14,
                ease: [0.16, 1, 0.3, 1],
              }}
              className="card-premium card-accent-top p-7 h-full"
            >
              <motion.div
                className="icon-tile p-3 w-fit mb-5"
                whileHover={reduced ? {} : { rotate: [0, -6, 6, 0], scale: 1.05 }}
                transition={{ duration: 0.45 }}
              >
                <item.icon className="h-5 w-5 text-primary" />
              </motion.div>
              <h3 className="text-heading-3 mb-2">{item.title}</h3>
              <p className="text-body text-muted-foreground leading-relaxed">{item.desc}</p>
            </motion.div>
          ))}
        </div>
      </div>
    </section>
  );
}

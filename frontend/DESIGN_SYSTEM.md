# E-Career (USAM) — Design System

The single source of truth for the platform's visual language. Everything here is
already implemented in `src/index.css`, `tailwind.config.ts`, and
`src/lib/motion-tokens.ts`. This document explains **what the tokens are, what
they mean, and the rules for using them** so the system stays coherent as pages
are built and refactored.

**Golden rule:** never hard-code a raw Tailwind palette class (`bg-gray-100`,
`text-blue-600`, `border-red-500`, `dark:text-gray-400`, …). Always use a
semantic token. An ESLint rule warns on violations. The token system is the only
thing that themes correctly across light / dark / night and RTL.

---

## 1. Design direction

**"Verified professional intelligence."** A career + hiring operating system that
must read as *trustworthy* first. The visual language is Apple/Increase/Linear-
adjacent restraint — warm paper canvas, one disciplined brand color, one signal
accent, typographic hierarchy over decoration, hairline borders over heavy
shadows. Marketing surfaces are expressive; app/dashboard surfaces are dense and
calm.

## 2. Color system

All colors are HSL CSS variables with three themes (`:root` light, `.dark`,
`.night`). Consume them through the Tailwind semantic names below — never the raw
`hsl(var(--…))` and never a palette number.

| Role | Token / Tailwind class | Meaning |
|---|---|---|
| Brand | `primary`, `primary-hover`, `primary-muted`, `primary-deep` | Brand ink `#092522` (was teal `#0A3836`, decision 0014). Primary actions, active states, "chamber" sections. |
| Signal | `signal`, `signal-foreground` | Single warm amber accent. "Pay attention here" — live dots, key highlights, verification. Used sparingly, never decoration. |
| Canvas | `background`, `foreground` | Warm paper `#F8F6F1` + warm near-black ink. |
| Surfaces | `card`, `surface-1/2/3`, `surface-elevated`, `popover` | Layered surfaces. `surface-2` = card wash, `surface-3` = teal-tinted. |
| Secondary | `secondary`, `accent`, `muted` (+ `-foreground`) | Soft teal mist / neutral fills. `muted-foreground` = secondary text. |
| Status | `success`, `warning`, `info`, `destructive` (+ `-foreground`) | Semantic status only. **Use these instead of green/yellow/blue/red palette classes.** |
| Location | `.location-remote`, `.location-hybrid`, `.location-onsite` | Job location-type badges (bg/text/border baked in). |
| Structure | `border`, `border-subtle`, `input`, `ring` | Warm hairlines + focus ring. |
| Sidebar | `sidebar`, `sidebar-*` | Admin/employer console shells. |

**Palette-class → token cheatsheet** (for refactoring drift):

| Don't write | Write instead |
|---|---|
| `text-gray-400`, `dark:text-gray-400` | `text-muted-foreground` |
| `text-gray-500/600/700` | `text-muted-foreground` or `text-foreground` |
| `bg-gray-50/100` | `bg-muted` or `bg-surface-2` |
| `border-gray-200/700`, `dark:border-gray-700` | `border-border` |
| `text-red-500/600`, `border-red-500` | `text-destructive`, `border-destructive` |
| `text-green-500/600`, `bg-green-500/5` | `text-success`, `bg-success/5` |
| `text-yellow-500`, `border-yellow-500/30` | `text-warning` (or `text-signal`), `border-warning/30` |
| `text-blue-600`, `bg-blue-600` | `text-info` or `text-primary`, `bg-primary` |
| `text-purple-*`, `border-purple-600` | `text-primary` / `border-primary` (no purple in this system) |
| `bg-amber-50 dark:bg-amber-950` | `bg-warning/10` (+ `text-warning` for text) |
| `text-emerald-500` | `text-success` |

### Contrast (WCAG 2.2, checked in CI)

`src/test/contrast.test.ts` parses the theme variables in `src/index.css`
(`:root` = light, `.dark`, `.night`), pairs each foreground with the background
it sits on, and fails below **4.5:1 for text** (1.4.3) and **3:1 for form-control
borders, focus rings and status icons** (1.4.11). Change a token and the test
tells you. Ratios today (light / dark / night):

```
kind pair                                                 light      dark       night      use
text foreground on background                             16.44      16.13      16.16      body text on page
text card-foreground on card                              17.43      14.91      15.50      text on cards
text popover-foreground on popover                        17.43      14.42      15.08      text in popovers/menus
text muted-foreground on background                       5.77       8.47       7.52       secondary text on page
text muted-foreground on card                             6.12       7.83       7.21       secondary text on cards
text muted-foreground on muted                            5.30       6.25       5.91       secondary text on muted fill
text primary-foreground on primary                        12.70      7.83       9.90       primary button label
text primary on background                                11.98      7.87       9.92       link / brand text on page
text primary on card                                      12.70      7.27       9.51       link / brand text on card
text primary-hover on background                          8.64       10.14      11.27      link hover on page
text secondary-foreground on secondary                    9.69       9.60       9.54       secondary button label
text accent-foreground on accent                          11.17      10.50      10.38      accent / hover row text
text brand-green-foreground on brand-green                4.54       4.54       4.54       .btn-green label
text brand-green-foreground on brand-green-hover          5.87       5.87       5.87       .btn-green hover label
text brand-green-hover on brand-green-soft                5.18       5.18       5.18       green chip text
text signal-foreground on signal                          7.82       10.07      10.49      signal badge label
text destructive-foreground on destructive                5.84       5.08       4.77       destructive button label
text success-foreground on success                        5.57       7.42       6.66       success fill label
text signal-foreground on warning                         4.72       9.36       9.61       solid bg-warning label (text-signal-foreground)
text info-foreground on info                              5.58       7.95       8.12       info fill label
text destructive on background                            5.51       5.03       4.94       error text on page
text success on background                                5.26       7.35       6.90       success text on page
text info on background                                   5.27       7.99       8.13       info text on page
text destructive on destructive/10                        4.65       4.59       4.57       text-destructive on bg-destructive/10
text success on success/10                                4.59       6.36       6.12       text-success on bg-success/10
text info on info/10                                      4.59       6.84       7.10       text-info on bg-info/10
text warning-foreground on warning/10                     15.99      9.86       10.06      text-warning-foreground on bg-warning/10
text primary on primary/10                                10.00      6.76       8.51       text-primary on bg-primary/10
text sidebar-foreground on sidebar-background             12.09      14.83      14.76      console sidebar text
text sidebar-primary-foreground on sidebar-primary        12.70      8.52       10.13      active sidebar item
text sidebar-accent-foreground on sidebar-accent          11.05      12.90      13.36      hovered sidebar item
text location-remote-text on location-remote-bg           4.63       8.74       8.99       remote badge
text location-hybrid-text on location-hybrid-bg           6.11       8.85       9.00       hybrid badge
text location-onsite-text on location-onsite-bg           4.78       8.16       8.29       on-site badge
ui   input on background                                  3.00       3.29       3.21       form control border on page
ui   input on card                                        3.19       3.04       3.08       form control border on card
ui   ring on background                                   11.98      9.91       10.56      focus ring on page
ui   ring on card                                         12.70      9.16       10.13      focus ring on card
ui   primary on background                                11.98      7.87       9.92       primary icon / underline
ui   destructive on background                            5.51       5.03       4.94       error icon / border
ui   success on background                                5.26       7.35       6.90       success icon / border
ui   info on background                                   5.27       7.99       8.13       info icon / border
ui   warning on background                                3.10       9.27       9.18       warning icon / border
deco border on background                                 1.31       1.76       1.50       decorative hairline, not asserted
deco border-subtle on background                          1.17       1.32       1.23       decorative hairline, not asserted
```

Rules that come out of it:

- `text-destructive`, `text-success`, `text-info` are safe on the page and on their own `bg-*/10` tint in all three themes. Use them for text.
- `text-warning-foreground` is the warning **text** colour (dark amber in light, light amber in dark/night) for `bg-warning/10..15` badges and alerts. A **solid** `bg-warning` fill takes `text-signal-foreground`. Do not use plain `text-warning` for text; it is for icons and borders (3:1).
- Form-control borders use `border-input` (3:1). `border-border` / `border-subtle` are decorative hairlines between surfaces and are reported, not asserted.
- Dark and night put dark text on the solid destructive and success fills (`destructive-foreground`, `success-foreground`), because both the fill and its text colour must clear 4.5:1 against the dark canvas.

## 3. Typography

Three families, loaded once in `index.css`:

- **Poppins** — UI workhorse. Body, nav, buttons, labels, tables, forms. Body
  weight 400, headings 500.
- **Fraunces** (editorial serif) — the signature voice for hero + section
  headers. Opt in via `.font-display`, `.text-display-serif`, `.text-hero-serif`,
  or `.serif-accent` (a single italic serif word inside a sans line).
- **JetBrains Mono** — data/stats/labels only. `.font-mono-data`, `.eyebrow-mono`.
  Use for scores, match %, IDs, counts.

**Type scale utilities** (use these, don't invent `text-[42px]`):
`text-display`, `text-heading-1/2/3`, `text-body-lg`, `text-body`,
`text-caption`, `text-overline`, plus serif `text-display-serif` / `text-hero-serif`.

Arabic: same Poppins stack falls back to Noto Sans Arabic; all layout uses
logical properties (`ps-/pe-/ms-/me-/start/end`) so RTL is automatic.

## 4. Spacing, grid, radius, shadow

- **Spacing:** Tailwind 4px base scale. Page rhythm via `.page-shell` (container +
  vertical padding), `.section-y` (marketing section rhythm).
- **Containers:** content `max-w-7xl` (via `container`), prose `max-w-3xl`, forms
  `max-w-2xl`.
- **Radius:** `rounded-xs → rounded-2xl → rounded-full` (token-backed).
- **Elevation:** `shadow-xs → shadow-xl` + `shadow-glow`. Prefer hairline borders
  over heavy shadows on app surfaces; reserve `shadow-lg/xl` for overlays and
  marketing lift.

## 5. Component primitives (composable CSS classes)

Built in `index.css @layer components`. Reuse these before writing bespoke markup:

- **Page structure:** `.page-shell`, `.page-header`, `.page-title` (serif +
  accent bar), `.page-subtitle`, `.section-heading`.
- **Surfaces:** `.surface-card`, `.surface-card-interactive`, `.paper-card`,
  `.paper-card-interactive`, `.card-premium`, `.card-accent-top`.
- **Marketing/hero:** `.hero-gradient`, `.hero-grid`, `.chamber`, `.chamber-grid`,
  `.glow-blob`, `.glass-panel`, `.section-band`, `.text-gradient-brand`.
- **Bits:** `.eyebrow` / `.eyebrow-mono`, `.pill-tag` / `.pill-tag-signal`,
  `.signal-dot`, `.icon-tile`, `.stat-tile` / `.stat-value` / `.stat-label`.
- **Interaction:** `.hover-scale`, `.press-feedback`, `.link-underline`, `.glass`.

Shared React primitives: `AppShell`, `PageHeader`, `StatCard`, `EmptyState`,
`Skeletons`, plus the full shadcn/ui set in `src/components/ui/`.

## 6. Motion system (two tiers)

Single library: **Framer Motion** (already installed). No GSAP/Lottie/Rive today
(see the redesign plan for when they'd be justified). Tokens live in
`src/lib/motion-tokens.ts` (`MOTION`) and mirror the CSS motion variables.

- **Tier 1 — Marketing (expressive):** scroll reveals, stagger, hero parallax,
  number tickers, hover lift. Use the `components/motion/` primitives
  (`ScrollReveal`, `StaggerContainer`, `StaggerItem`, `AnimatedCard`,
  `TextReveal`, `CountUp`, `PageTransition`).
- **Tier 2 — App/dashboard (restrained):** ≤200ms, layout animations for list/tab
  changes, no scroll storytelling. Keep dashboards calm.

**Rules:** reference `MOTION` tokens instead of inline `{duration: 0.4}` literals;
every motion must respect `prefers-reduced-motion` (the `components/motion/`
primitives and `index.css` already guard this globally).

## 7. Icons

**lucide-react**, exclusively. Consistent stroke/size. Do not mix icon libraries.

## 8. Rasheed (character)

One character system: `RasheedAvatar` (SVG, 4 expression states) + `RasheedScene`
(half-body presenter) + `RasheedCompanion` (global assistant widget), driven by
the semantic `rasheed-state` store (idle/greeting/talking/thinking/…). A 3D GLB
path (`Rasheed3DOrFallback`, three.js) exists and auto-activates if/when a
validated `rasheed.glb` asset is added — until then the animated SVG is the live
character. Any component can open/drive Rasheed via the `rashid:open` /
`rashid:open-tool` window events. Do not introduce a second character
implementation.

## 9. Themes & RTL

Three themes via a root class (`.dark`, `.night`); light is default. Theme switch
uses the View Transition API with a reduced-motion fallback. All three are
first-class — anything you build must look correct in all three, which is exactly
why raw palette classes are forbidden (they only define one or two shades).

# Design tokens (from `frontend/src/index.css`, `tailwind.config.ts`, `tailwind.usam.ts`, `src/styles/motion-tokens.css`)

## Colour (HSL variables, light mode)
| Token | Value | Use |
|---|---|---|
| `--primary` | 178 72% 13% (#0A3836) | brand teal |
| `--primary-hover` / `-muted` / `-deep` | 178 66% 19% / 178 38% 90% / 178 78% 9% | states, tints |
| `--signal` | 38 92% 55% | amber accent |
| `--brand-green` (+hover, soft) | 158 64% 40% / 158 66% 34% / 158 55% 92% | CTAs, chips |
| `--background` / `--foreground` | 40 30% 97% / 200 12% 10% | page |
| `--card`, `--popover` | 0 0% 100% | surfaces |
| `--surface-1/2/3`, `--surface-elevated` | white / 40 24% 94% / 178 20% 88% | layers |
| `--secondary`, `--accent`, `--muted` | 178 26% 86% / 178 30% 93% / 40 20% 93% | fills |
| `--destructive` / `--success` / `--warning` / `--info` | 0 84% 60% / 152 60% 40% / 38 92% 50% / 210 80% 55% | status |
| `--border`, `--border-subtle`, `--input`, `--ring` | 40 14% 85% / 40 16% 90% / 40 14% 85% / 178 72% 13% | lines |
Dark mode overrides exist further down `index.css` (class `.dark`).

## Type
Latin: Inter. Arabic: Cairo first. Switched by `--usam-font` on `[lang^="ar"]` and `[dir="rtl"]` (`tailwind.usam.ts`). RTL stylesheet: `index-rtl.css`.

## Radius
`--radius-xs` 0.25rem, `-sm` 0.375rem, `--radius` 0.5rem, `-lg` 0.75rem, `-xl` 1rem, `-2xl` 1.5rem, `-full` 9999px.

## Shadow
`--shadow-xs` to `--shadow-xl`, `--shadow-glow` (teal 12%).

## Blur
4, 8, 16, 24 px.

## Motion
General: durations 50, 150, 250, 400, 600 ms; easings default, in, out, spring (`cubic-bezier(0.34, 1.56, 0.64, 1)`).
USAM kit: hover 160 ms, page fade 250 ms (admin 150 ms), dialog 200 ms, sidebar 250 ms, stagger 40 ms, chart draw 600 ms, hero 5000 ms; easings standard `(0.22, 1, 0.36, 1)` and drawer `(0.32, 0.72, 0, 1)`; rise 8 px, slide 16 px, dialog scale from 0.96. All set to 0.01 ms under `prefers-reduced-motion: reduce`.

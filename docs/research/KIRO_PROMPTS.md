# Kiro prompts for the research wave (specs 11 to 14)

## Install
Unzip into the repository root `M:\job already web for jobs\E-Career`. It only ADDS files:
`.kiro/steering/05-research-adoption.md`, `.kiro/specs/11-…` to `14-…`, `docs/research/`, `KIRO_PROMPTS.md`.
Pull the latest `development` first, then create a local branch `kiro/research-wave-2026-12`. Never push.

## MASTER PROMPT (paste into Kiro)
```
Read every file in #steering (00-ground-rules, 04-go-live-mandatory and the new 05-research-adoption),
#[[file:docs/research/REPOS.md]] and #[[file:docs/research/RASHID_CHARACTER_BRIEF.md]].

Execute these specs in this exact order, one task at a time, each task in its own local commit with tests:
1. 14-top-enhancements-and-fixes, Part A only (A1 to A5)
2. 13-admin-ai-cost-center
3. 11-rashid-living-character
4. 12-oss-integrations
5. 14-top-enhancements-and-fixes, Part B (B1 to B10)
At the end of each spec write audit/PHASE_<nn>_REPORT.md, show me the summary, and wait for my "continue".

HARD RULES:
- Extend, never rebuild or delete working features. Additive migrations only. Old paths stay behind flags.
- Re-verify every file path and line against the current code before editing; if already fixed, say so and skip.
- Every new library or service: fill docs/COMPONENT_ADOPTION_CHECKLIST.md in the commit or PR text, pin the exact
  version, no version newer than 7 days, no AGPL/SSPL/BSL in the app, heavy libraries run out of process.
- Every AI call goes through the single gateway. Never print, log or commit any key or backend/.env.
- Every new user feature is a catalogue feature with kill switch, package value, grants, AR/EN labels,
  and the go-live inventory, registry and no-stubs gates stay green. No stubs, mocks or "coming soon".
- Rashid reacts only to first-party events under granted consent purposes. No screen recording.
- Measure before and after for every integration in spec 12 and put the numbers in the report.
- Stop and ask me before: anything destructive, any credential (WhatsApp, voice vendors, Rive), real money,
  switching entitlements from shadow to enforce, or choosing the Rashid renderer default.
- Local commits only. Never git push.

Start now with spec 14 Part A, task A1.
```

## Resume prompt
`Continue from the first unchecked task in spec <nn>. Same rules as the master prompt.`

## Single-spec prompts
- `Execute spec 13-admin-ai-cost-center. Seed model prices from first-party Claude pricing and mark Bedrock prices as owner-to-confirm.`
- `Execute spec 11-rashid-living-character. Use the vector renderer until I add docs/research/rashid-reference/ and the Rive file.`
- `Execute spec 12-oss-integrations item <n> only, with baseline numbers first.`

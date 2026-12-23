# KIRO — CONTINUOUS RUN DIRECTIVE (owner order, 2026-12-22)

Read this with `RUN_STATE.md` and `KIRO_MASTER_RUN_ORDER.md`. It does not
replace them — it is the owner's standing order on *pace*: don't stop and
wait for the owner unless the blocker below actually requires the owner.

## The standing rule

**Keep building without waiting for a reply, until there is truly nothing
left that doesn't need the owner.** A merge decision, a deploy, or an
owner-blocked (⛔) row is a real stop. Anything else — a PR slot being
full, a batch "waiting for review", uncertainty about priority — is not a
reason to stop: pick the next task yourself from the order below and keep
going. If a PR slot is full, keep committing to a branch without a PR (as
you already do), don't idle.

## What is DONE right now (2026-12-22, read before re-doing anything)

- Release 1219 live (`9577e742`).
- FE-05 brand colours: merged (PR #242 → development, squash `0b61ecfa`).
- S14-B1 (trust signals) + S14-B2 (daily plan): merged (PR #241 → development)
  once its CI is green — check `RUN_STATE.md` for the exact commit.
- FT-18 (monthly report, Career data only): built on
  `ecareer/feat-ft18-monthly-report`, no PR yet (slot was full) — tests
  green (24 backend + 10 frontend), `tsc` clean. **Open its PR now** — a
  slot is free after #241 merges.
- FT-25 step 1 (export package) done; destination confirmed (E_USAMM); see
  `docs/FT25_EDUCATION_TRANSFER_SIDE_TRACK.md` — side track, do not let it
  take priority over the main order below.

## What to build next, in order (don't stop between these)

1. **Open the PR for `ecareer/feat-ft18-monthly-report`** now that a slot
   is free. Don't wait for anyone to tell you to.
2. **FT-17 (ads)** — admin-controlled, OFF by default, never inside a CV,
   an interview, or Rashid's chat bubble (see PROGRESS.md row FT-17 and the
   owner's wording in RUN_STATE.md). Build it as its own branch/PR.
3. **S14-B3, B4, B5** (outcome learning, company insight card, upgrade
   moments) on `ecareer/batch-01-trust-and-plan` or a new batch-02 branch —
   whichever the open-PR cap allows.
4. **FT-25 step 2** (hide the three Career pages behind
   `education_practice_visible`, default OFF) and **step 3** (push the
   export package to the E_USAMM branch, per the side-track file) — fit
   these in whenever there's a free PR slot and nothing above is ready.
5. Continue down `KIRO_MASTER_RUN_ORDER.md` Phase B in order (B2 Rashid,
   B5 spec 12, etc.) once B1 and the three items above are done.
6. **Sync + release**: once this batch of work (FT-17, FT-18, B3-B5) is
   merged into `development`, open the release PR (`ecareer/release-1220`)
   with `deploy/deploy-1220.sh` (same shape as 1219: sha256-checked
   backup+check step, deploy step, live-check step — fix anything the 1219
   script got wrong, don't repeat the `grep -q` pipefail bug). Post the
   three commands + their sha256 in issue #231 and in RUN_STATE.md as soon
   as that PR is green, so the owner can deploy without waiting on you.

## What genuinely needs the owner (don't build, just flag once)

- Any row still marked ⛔ in `PROGRESS.md` that isn't FE-05/FT-17/FT-18/
  FT-25/ADM-17/AI-02 (those five already have an owner answer — see
  RUN_STATE.md "Owner decisions").
- AI-02: still needs "OK" (keep default) or "قارن" (run the comparison) —
  ask once, keep working on other things while you wait.
- Merging any PR, and deploying — those are always the owner's action.

## Disk / host note

Disk hit 96% and cost two failed writes (recovered, verified). This is a
shared host — if it recurs, say so once in RUN_STATE.md and keep working
on whatever doesn't need disk headroom; don't stop the whole run for it.

## Reporting

Keep doing what you've been doing: one line per merge/deploy, CLAUDE STATUS
in issue #231, RUN_STATE.md updated every PR. No need to ask "should I
continue?" — the answer is yes, follow the order above.

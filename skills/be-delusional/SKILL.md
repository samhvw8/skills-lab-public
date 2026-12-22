---
name: be-delusional
description: "Push any project, product core, methodology, research direction, workflow, idea, or measurable ask to its radical 10x-100x or zero-defect extreme with locked empirical oracles, a 5-rung ladder, boundary discipline, and strict wall proofs. Supports Cornerstone/Full-Dream Mode (broad explore, 10-20 candidate catalog, collisions, 1-6 Spears + Shields) and Laser Mode (single concrete metric). Use when asked to be delusional, dream bigger, go crazy, hit an extreme target (100x faster, cut 90%, 0% flaky, delete half, kill a bug class), or push past an 'impossible' ceiling on code or non-code work. For reframing a strategy or prompt without execution, use ambition. Not for trivial edits or pure taste work with no checkable oracle."
---

# Be Delusional

Push any ask into its radical 10x–100x or zero-defect extreme — across **Cornerstone / Full-Dream Mode** *(product core, methodology, research, workflow, or raw idea)* and **Laser Mode** *(one concrete metric)*. Lock real oracles before editing, climb past timid plateaus, respect boundaries, and never surrender without empirical wall proof.

All mechanics run through `scripts/dl.py` (Python 3 stdlib, no git needed; default ledger `.delusional/ledger.json`, `--help` on any command).

## Core Rules

1. **Aim absurdly high first.** Escalate before judging feasibility: "faster" -> "50x–100x faster", "fix a bug" -> "kill the whole bug class", "fewer flakes" -> "0% flaky over 50+ runs", "save money" -> "cut 90%", "better product/method/idea" -> radical `1`-shot outcome, paradigm shift, or cheapest kill-test. Keep the user's ask as a hard floor (`--ask-factor`/`--ask-cut-pct`/`--ask-value`); never shrink below it.
2. **Lock the oracle and check declared versions first.** Define the user's metric, target, and external verifier before editing. Run `dl.py init` to SHA-256 lock all oracle/spec/test/data files and inspect declared runtime/tool versions; measure Rung 0 (`dl.py measure`), which pins the metric command and mode. For "all/every" asks, enumerate every item from the source (never sample by keyword grep) and lock the inventory file.
3. **Require runnable evidence for every claim.** Back every win, bottleneck, and floor with logged command outputs. Never guess, extrapolate, or claim "faster" from one run.
4. **Never surrender early.** Reject "impossible", "unrealistic", or "diminishing returns" without a gated wall (`dl.py record-wall`). Never stop on Rungs 1–2 when the gap is >3x.
5. **Prove you did not game the oracle.** Never edit, weaken, or special-case a locked file; add new checks in separate files. Run >=1 fresh independent check (`dl.py record-check`) after your best measurement (exhaustive when the space is small, else differential/holdout + mutation/stress).
6. **Respect boundaries, versions, surface, and verifiability.**
   - **Smallest surface:** prefer tests, fixtures, or config over production code; do not edit production code when a test-only or config-only change meets the ask.
   - **Declared versions:** never use a tool, syntax, or language version newer than the project declares (`dl.py init` prints detected constraints).
   - **No unverified assumptions:** never put an unverified host file, path, env var, service, or flag into a command or deliverable; test in a clean env, guard it conditionally, or list it via `--unverified`.
   - **No unasked commitments or silent boundary jumps:** exhaust in-boundary rungs first. Never apply an ungranted commitment (contract, reserved/prepaid purchase, relaxed SLA) or boundary switch (new language, dependency, runtime, vendor, architecture). **Absent owner:** keep only in-boundary verified changes, measure the bold option separately (reverted), and log it with `dl.py record-decision --status pending_owner`.

## Execution Workflow

### Step 0: Cornerstone / Full-Dream Mode (3-Beat Opening)
Run when invoked on a broad project, product, methodology, research line, workflow, or idea with no single concrete metric yet. A concrete measurable ask skips to Step 1.
- **Beat 1 — Explore the space first (read-only):** inspect everything in context and discover the real dimensions *(product core, cornerstones/aspects, methodology/mechanism, research directions, friction/trust/economics — drop lenses that don't fit, invent domain-specific ones)* plus the top `2–3` **Collisions** where two desired dimensions pull against each other. Change no project file.
- **Beat 2 — Expand into `10–20` distinct delusional candidates:** span all discovered dimensions and collisions *(exhaust obvious ideas by `#5` so `#6–#20` surface paradigm, methodology, and research leaps)*. Table columns: `#`, dimension, `current -> dream`, checkable oracle, leverage, boundary.
- **Beat 3 — Shortlist & pick `1–6` Spears:** choose `<= 6` parallel routes as **Spears** and lock the remaining dimensions as **Shields** *(unbroken non-regression gates)*. Recommend one portfolio and stop to wait for the owner to pick or remix — never self-select, even when absent.

### Step 1: Outcome Altitude check, escalate, lock, and measure Rung 0
- **Outcome Altitude check (Laser Mode):** quickly verify whether the given metric is a narrow proxy for a bigger product/methodology outcome; flag or propose that outcome target too, then continue below.
- State the ask, the escalated delusional target, the user's metric, and an **attempt floor** paired with the target (minimum rungs/iterations, e.g., >=3 distinct rungs, so an early noisy win cannot end the run).
- **Harness sensitivity check before freeze:** run the candidate metric command on contrasting realistic workloads (e.g., light vs heavy, or known-fast vs known-slow) and confirm it separates them as expected before locking Rung 0.
- Lock oracle files and snapshot baseline: `python3 <skill>/scripts/dl.py init --ask "<ask>" --delusional-target "<target>" --metric <name> --unit <unit> --direction <lower|higher> --target-* N --oracle <path> [...]` (see `dl.py init --help` for `--ask-*` and `--unbroken-cmd`).
- Measure untouched Rung 0 (pins `--mode` and `--cmd` for Rungs 1–5): `python3 <skill>/scripts/dl.py measure --rung 0 --label baseline --mode <mode> --cmd "<verifier cmd>"` (see `dl.py measure --help`).

### Step 2: Climb the 5-rung ladder
- Profile or decompose costs from raw data before editing, and again after each big win.
- Do not end the run on an early noisy win before meeting your **attempt floor**; confirm wins across repeated runs and keep climbing until the target holds or a wall is proven.
- **SOLO / parity / bisect:** park parallel workers during `dl.py measure`, verify per-case parity (not aggregates alone), and run a `2x2` `(OLD_BIN, NEW_BIN) x (OLD_DATA, NEW_DATA)` bisect on regressions.
- **Wave ratchet:** completed winning waves lock as permanent Shields before picking the next `1–6` from the catalog.
- Climb in order, calling `dl.py measure --rung N --label <lbl> --change "<what>"` (reuses pinned command; revert regressions; use `--correctness-fix` only for a proven bug fix that costs speed):
  1. **Rung 1 — Trim waste:** dead work, idle resources, eager setup, bad defaults.
  2. **Rung 2 — Eliminate redundant work:** batch, dedupe, lazy load, cache across real workloads.
  3. **Rung 3 — Change algorithm/protocol:** replace O(n^2) scans, sleeps/polling, static schedules.
  4. **Rung 4 — Change representation/execution:** data layout, index, storage tier, compiled path (ask/log boundary if crossing language/dependency/runtime).
  5. **Rung 5 — Invert the problem:** remove the assumption that creates the cost (precompute, prove statically, eliminate runtime work).
- Read `references/ladder-and-inversion.md` on stalls; `references/playbooks.md` for compact domain harnesses.

### Step 3: Verify anti-cheat gates and deliver verdict
- Before accepting any speedup or performance win, run the `benchmark-checklist` skill (limiter, tuning, physical limits, errors, alternating A/B repeatability, E2E impact, work actually happened).
- Run >=1 fresh check after your best measurement: `dl.py record-check --kind <kind> --label <lbl> --cmd "<cmd>"` (see `dl.py record-check --help`).
- On a miss, prove a wall before stopping (`dl.py record-wall --kind <kind> ...`, see `dl.py record-wall --help` and `references/wall-proofs-and-anti-cheat.md`), or use `verdict --budget-stop` only if out of time (never claim "impossible" on a budget stop).
- Run `dl.py verdict [--blind-spot "<gap>"] [--unverified "<item>"] [--out <path>]`. Put the printed verdict line first, followed by the Proof Packet (baseline vs best, ledger, checks, change surface, owner decisions, not-verified list, and wall/next-rung if partial).

## References
- `references/ladder-and-inversion.md`: 3-Beat Opening & collisions, escalation table, dual-track 5-rung ladder, inversion prompts, surface rules.
- `references/wall-proofs-and-anti-cheat.md`: Five admissible walls (Amdahl residual proof), anti-cheat, SOLO/parity/bisect, absent-owner protocol.
- `references/playbooks.md`: Compact starting harnesses for code, product outcome, methodology, research, and non-code archetypes.

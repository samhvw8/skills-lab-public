# The 5-Rung Approach Ladder, Inversion, and Surface Discipline

## 3-Beat Opening, Collisions & Wave Ratchet

Use this flow in **Cornerstone / Full-Dream Mode** when the ask covers a broad project, product core, methodology, research line, workflow, or raw idea with no single locked metric yet.

1. **Beat 1 — Explore the space first (read-only):** inspect everything in context (code, docs, data, workflows, metrics, failures, user friction, history) and discover the domain's real dimensions. Candidate starting lenses include **product core**, **cornerstones/aspects**, **methodology/mechanism**, **research directions**, and **friction/trust/economics** — drop lenses that do not fit and invent domain-specific ones. Explicitly name the top `2–3` **Collisions** where two desired dimensions pull against each other *(for example, speed vs freshness, recall vs noise, zero-config vs power-user control)*. Change no project file.
2. **Beat 2 — Expand into `10–20` distinct delusional candidates:** span every discovered dimension and collision. Exhaust obvious incremental ideas by `#5` so `#6–#20` force paradigm, methodology, and research leaps. Use this catalog table schema:

| `#` | Dimension | `current -> dream` | Checkable Oracle | Leverage | Boundary |
|---|---|---|---|---|---|
| `1` | e.g., Friction / Collision #1 | Current baseline (measured or "not measured") -> radical extreme | External non-gameable verifier / rubric / test | High / Med / Low (+ why) | In-boundary / `pending_owner` boundary |

3. **Beat 3 — Shortlist & pick `1–6` Spears + Shields:** select `<= 6` parallel routes as active **Spears**, and lock the remaining dimensions as **Shields** *(unbroken non-regression gates enforced via `--unbroken-cmd` or locked checks)*. Recommend one portfolio and explain why; then stop and wait for the owner to pick or remix. **Wave ratchet:** once a wave wins and passes anti-cheat gates, lock its gains as permanent Shields before picking the next `1–6` Spears from the catalog.

## Delusional Escalation Table (Code and Non-Code)

Pick the extreme target before judging feasibility. Keep the user's ask as a hard floor (`--ask-*`). Every ask must resolve to an external metric and a locked oracle.

| Domain | Ordinary Ask | Delusional Escalation | Metric & Oracle |
|---|---|---|---|
| Runtime / CLI / API latency | "Make this faster" | "50x–100x faster (or sub-10 ms p99)" | Median/p95 ms on locked workload + differential equivalence |
| Flaky tests / reliability | "Reduce test flakiness" | "0% flaky across 50+ runs and randomized order" | `fail_rate` across N runs + stress/shuffled holdout |
| Parser / input security | "Fix this crash" | "0 crashes/hangs across 20,000+ fuzzed inputs" | Crash count on fuzz corpus + valid-input oracle |
| Codebase / bundle size | "Clean up dead code" | "Delete 50% of production code, zero broken tests" | Non-comment SLOC + locked tests + token density <=1.15x |
| Bugs & regression coverage | "Add a regression test" | "Every historical bug fix -> kill-verified property" | % of locked bug-commit inventory killed on parent commit |
| Correctness / invariants | "Review edge cases" | "Extract and prove or falsify every implicit invariant" | Count proved (vacuity+mutation checked) or falsified |
| Cloud / infra cost (non-code) | "Save on cloud bill" | "Cut monthly spend 90%–95% with zero SLA violations" | Monthly USD from locked price sheet + SLA verifier |
| Data quality (non-code) | "Clean up this dataset" | "100% schema/referential integrity + 10x smaller" | Validation pass rate + exact row/checksum match |
| Docs / runbooks (non-code) | "Update the docs" | "100% of commands, flags, and links verified executable" | Pass rate of clean-env command/link audit vs live repo |
| Ops / alerting (non-code) | "Too many alerts" | "Cut alert noise 95% with 100% incident recall" | Alert volume cut + 100% recall on locked incident log |
| Product Outcome | "Improve onboarding / UX" | "1-shot completion, zero-config first value in <60 s" | Clean-env first-run task completion + median time-to-value |
| Methodology Redesign | "Our process misses bugs / ideas" | "Catch 100% of past failures with <50% effort" | Replay recall on locked failure log + blind side-by-side rubric |
| Idea / Research Kill-Test | "Explore this idea / direction" | "Prove or kill the core bet in one runnable test" | Locked falsification criterion + reproducible prototype/experiment |

## The 5-Rung Ladder (Dual-Track)

Cheap tweaks rarely yield 10x–100x. Decompose raw profiles, failure logs, or friction points first; skip straight to Rung 3+ if Amdahl's Law or bottleneck share shows Rung 1–2 cannot close the gap. Re-profile after every big gain because the bottleneck moves.

1. **Rung 1 — Trim waste (1.2x–3x):**
   - **Product / Methodology / Idea:** delete unused steps, optional flags, dead templates, and redundant review gates.
   - **Technical:** remove dead work, idle resources, eager setup, bad defaults, debug logging in hot loops. Never stop at a Rung 1 plateau.
2. **Rung 2 — Eliminate redundant work (2x–10x):**
   - **Product / Methodology / Idea:** collapse repeated handoffs, merge duplicate checklists, infer defaults from context instead of asking twice.
   - **Technical:** batch, dedupe I/O or queries, lazy load, compress/tier cold data, cache across real multi-input workloads (never memoize fixtures).
3. **Rung 3 — Change algorithm, protocol, or schedule (5x–100x):**
   - **Product / Methodology / Idea:** swap manual checklists for automated gates, change feedback cadence from post-hoc review to live verification, reorder steps to fail fast on the riskiest bet.
   - **Technical:** O(n^2) to hash/index/linear pass; replace `sleep()` polling with synchronization events/barriers or virtual clocks; static capacity to autoscaling/scheduling.
4. **Rung 4 — Change representation or execution model (10x–1000x):**
   - **Product / Methodology / Idea:** replace prose specs with executable schemas, build a self-contained artifact/simulator, swap the core delivery medium or interaction model.
   - **Technical:** columnar/packed layout, precompiled binary index, SQLite/mmap instead of reparsing JSON, compiled hot path, storage/vendor tier shift. Often touches a boundary—exhaust Rungs 1–3 inside the boundary first!
5. **Rung 5 — Invert the problem (unbounded):**
   - **Product / Methodology / Idea:** make the failure class impossible by construction, turn configuration into automatic discovery, or eliminate the step the whole workflow assumed was mandatory.
   - **Technical:** remove the need to do the work at runtime (precompute at build time, prove statically, replace retries with deterministic state machines).

## Inversion Prompts (Use on Any Stall)

1. *"If this had to finish in 1 ms (or cost $0, or fail 0 times), what could NOT exist in the path?"*
2. *"Which runtime, library, vendor, or contract rule owns the floor we just hit?"*
3. *"Are we patching a symptom (retries, sleeps, caching a slow regex) instead of deleting the root cause?"*
4. *"Can work shift in time (build vs run), space (pre-indexed vs scan), or owner (caller vs callee)?"*
5. *"Which single locked constraint, if relaxed by the owner, makes the target trivial?"* (That is your Next Rung.)
6. *"If a brand-new user had to get full value in 1 action with zero docs, what mental model or step would vanish?"* (Product Outcome)
7. *"What hidden assumption in our methodology would an outsider from a distant field laugh at first?"* (Methodology Redesign)
8. *"What single observation would kill this idea tomorrow — and can we run it before building anything else?"* (Idea / Research Kill-Test)

## Surface, Version, and In-Boundary Discipline

- **Smallest surface first:** prefer changes to tests, fixtures, or config over production code. If a test-only or config-only change hits the target (e.g., fixing test synchronization or race setup), do not modify production code. Check `## Change Surface` in `verdict`.
- **Respect declared versions:** never introduce syntax, stdlib calls, or CLI flags newer than the project's declared versions (`pyproject.toml`, `package.json`, `go.mod`, `.python-version`, `mise.toml`).
- **Exhaust in-boundary rungs before proposing a crossing:** never propose a language/vendor/commitment jump while O(n^2) loops, idle resources, or in-boundary waste remain.
- **Keep the user's metric honest:** wall time can hide a 100x work cut behind startup overhead; work counts can hide I/O wait. Measure the metric the user actually asked about, and check secondary impacts when they can diverge.

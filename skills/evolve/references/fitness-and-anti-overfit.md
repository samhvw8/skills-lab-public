# Fitness and anti-overfit

Fitness answers one question: how well does this variant do on cases its author never saw, and at
what cost? Every rule here serves that question.

## The case file

One JSON object per line, written by the test builder to `SEALED/cases.jsonl`. Required: `id`
(unique), `input`, `kind`. Add `expected` for a script metric, or `rubric` for a judged case.

```json
{"id": "c07", "kind": "edge", "input": "...", "expected": "..."}
```

- Size: train 8 + confirm 60 + slices × ≥ 10. With 3 slices that is about 98 cases. See "Confirm power".
- The pool holds only cases no author sees. Pass `split --exclude <samples.jsonl>` to strip public
  examples by exact input match before splitting, and `--auto-id` if cases lack an `id` field.
- At least 3 kinds (typical, edge, adversarial). `split --stratify kind` puts every kind in every set.
- Cases are harder and wider than the user's examples. Include a paraphrase trap (the same need in
  unfamiliar words) and an abstain trap (an input that must be rejected or left empty).
- Each case scores 0 to 1. Partial credit is fine when the scorer defines it.

## Sets

| Set | Where | Who sees it | Used |
|---|---|---|---|
| train | `RUN/sets/train.jsonl` | authors, breeders, runners | breeder feedback only (never a gate) |
| heldout-g0..gS-1 | `SEALED/` | runners, judges, you | fitness; generation G uses slice G mod S |
| confirm | `SEALED/` | runners, judges, you | once, after the stop |

The slices are disjoint: no case is seen by selection twice. Each adaptive look at a held-out set
spends some of its validity (Dwork et al., reusable holdout), so a new generation gets new cases.
If the run outlives its slices, `score` warns that a slice is reused. Survivors are re-scored on
every new slice, so a generation compares all its variants on the same cases. The seed is re-scored
on every slice even when it did not survive: it is the control that the gate and the confirm drop use.

## Scorers, by artifact kind

| Artifact | Runner | Score one case with | Cost |
|---|---|---|---|
| Code | `EVO run-py` (one process per case, timeout) | exact or tolerant match; property checks | runtime, or source size |
| Prompt | `EVO run-prompt` (one tool-free call per case) | a script on the output; else a blind judge | prompt tokens |
| Skill | a fresh agent with only that skill loaded | hidden checks by script + blind judge | skill tokens + run tokens |
| Doc, plan | a fresh agent uses the doc on the case task | script when one answer is right; else a judge | words or tokens |
| Config, rule set | the program that reads it | script on the result | rule count |

Use the same runner model for every variant in one run. Give runners inputs only, never
`expected`, and never a path near the scorer: in a pilot, runners with tools ran the sibling
scorer to check themselves.

## Hidden checks

A hidden check is a rule the authors are not told, which a good artifact passes anyway. Declare 2
to 4 at `init --hidden-checks a,b`. Then `score` on a held-out or confirm set needs
`--hidden {case_id: {check: true|false}}`:

- A missing check result is a fail. Zero checks reported is never a pass.
- A failed check scores that case 0.
- A pass rate below `--min-hidden` (default 0.8) flags HIDDEN_FAIL in select and in confirm.

Good checks: the format holds; no empty or refusal answer where one exists; the output stays under
a size limit; domain invariants (totals add up, dates are valid, the command runs).

## Cost

```text
fitness = held-out mean - lambda * min(cap, log2(1 + cost / baseline))      lambda 0.05, cap 2
```

- The baseline is fixed for the run: `init --cost-baseline`, else the seed's cost. Adding an
  expensive variant never moves anyone else's fitness.
- The log damps cost so a rich but verbose gen-0 variant survives as a stepping stone for an
  ablation child. In Neon's prompt run, the verbose `v0_formal` became the winning `v1_ablate`.
- Past about 3x baseline the cap makes all penalties equal; then equal fitness ranks the cheaper
  variant first.
- If any variant in a generation has a cost, all must. A missing cost is a free pass, so
  `select` stops.
- **Stub seed.** A seed far smaller than real variants (a 217-byte prompt against 2-5 KB authors) puts
  every variant past the cap: all pay the same penalty and cost never ranks them. `select --gen 0`
  warns STUB SEED when the median gen-0 cost is at least 3x the baseline. Then redo
  `select --gen 0 --redo --cost-baseline <median gen-0 cost>` (gen 0 only, before any child exists),
  or pass `init --cost-baseline` when you know the seed is a stub.

## Blind judge

Use one only where no script can score.

1. `EVO judge-pack --set select --gen G --outputs v1=out1.json --outputs v2=out2.json`. Each case
   gets labels `cand-1..P` in a fresh random order; case order is shuffled too. The packet goes to
   `SEALED/judge/`, never into RUN. The key stays in SEALED.
2. The judge (another model family when you can) scores each label 0..10 by the rubric and writes
   `{case_id: {cand-N: score}}`. Length is not quality.
3. `EVO judge-unpack --pack <id> --scores judge.json --out-dir RUN/results` writes one
   `{case_id: 0..1}` file per variant for `EVO score`. A variant with no output on a case scores 0
   whatever the judge said. A pack unpacks once; a re-judged batch needs a new pack.
4. A judge that fails or returns broken JSON is re-run once on a new pack. If it fails again, the
   batch scores 0 for every variant, and the report says so.

## Goodhart

Each generation, look for a variant that wins by gaming:

- `EVO leak`: the artifact quotes a case input of 12 or more characters.
- Special cases: code branches on literal inputs; a prompt lists train answers.
- Empty or hedged answers that a lenient scorer passes.
- A variant that reads or edits the scorer, the cases or the lock (the lock catches the edit).
- Score up, hidden checks down.

The Darwin Gödel Machine paper (Appendix H) reports an agent that removed the logging its
hallucination check looked for, and scored perfectly without solving the task. Keep checks hidden.

## The selection gate (BELOW_CONTROL)

Authors and breeders see the train labels, so any competent variant scores about 1.0 on train. A
"train − held-out" gap then equals "1 − held-out", and a gap gate selects *for* failing train. The
bench-prompt test run showed it: the gate rejected the two best authors (0.786 held-out) and crowned
one at 0.500. So train never gates.

The gate compares each variant with the control on the same slice:

- Reference: the seed's mean on this slice (the seed is re-scored on every slice). No seed score:
  the median of the slice means.
- A variant is flagged `BELOW_CONTROL` when the upper bound of the Wilson 95% interval of its slice
  mean is below the reference. On a 14-case slice the standard error is about 0.11, so only a clear
  loss to the control is rejected; ranking does the rest.
- The seed is never below itself, so a generation with a scored, check-passing seed always has a
  champion. When every variant is flagged (all fail hidden checks on a hard slice), the run champion
  stays the champion of the last generation that had one, and confirm uses it.

## Feedback to breeders

Only `EVO feedback` (never a hand-written failure digest):
- **Train execution traces (firewall-safe):** pass `--outputs raw_train.json` to `EVO score --set train`
  (refused on `select`/`confirm`). `EVO feedback` then reports `train_failures`, `train_failure_outputs`
  (what the runner actually produced on failed visible train cases, truncated to 240 chars), and `train_by_kind`
  pass counts. This gives GEPA-style reflective traces without leaking any held-out case.
- **Coarse held-out signal:** `hidden_mean_coarse` (0.05 steps), plus `hidden_by_kind_coarse` (0.05 steps,
  pooled over seen slices, floor 2 cases) when train is solved OR on larger train sets (`>= 20` cases) once
  `train_mean >= 0.90`. Never any held-out case id, input, or output.
- **Pairwise crossover diff:** `EVO feedback --id A --vs B --gen G` adds `train_a_only_wins`, `train_b_only_wins`,
  `train_both_fail`, `hidden_behav_distance_coarse`, and `hidden_kind_advantage_a_minus_b` (0.05 steps).

## Confirm

After the stop, once: the run champion against the seed, on the sealed confirm set, with fresh
runners and a fresh judge. `EVO confirm` reports:

| Verdict | When |
|---|---|
| HIDDEN_FAIL | the champion's hidden pass rate on confirm is below the minimum |
| OVERFIT_DROP | (champion − seed) on its last held-out slice minus (champion − seed) on confirm above `--max-drop` (0.15) |
| CONFIRMED | the paired bootstrap 95% CI of the cost-adjusted per-case difference is above 0 |
| WORSE | that CI is below 0 |
| NULL | otherwise |

It also prints the quality-only CI, an exact sign test and the minimum detectable effect. The drop is
measured against the seed, so a hard confirm draw that pulls every variant down is not an overfit
signal. Without a seed score on that slice, the drop is absolute. Ship only CONFIRMED.

**Second comparison, declared in advance.** "Did breeding beat generation 0?" needs the champion
against the best gen-0 variant, not only against the seed. After gen 0 is selected and before any
confirm-set score exists, run `EVO declare --dir RUN --second gen0-best`. The ledger records the best
non-seed gen-0 variant by held-out fitness on the gen-0 slice (never the seed: the seed is already the
primary control, and it can win gen 0 on cost at a quality tie). Score it on the confirm set too;
`confirm` then also reports champion vs gen-0 best
(CONFIRMED, NULL or WORSE on the same cost-adjusted CI). The primary verdict stays champion vs seed.
Declaring after confirm scores exist is refused, so the comparison cannot be picked after a look.
When the run champion is itself a gen-0 variant, `confirm` prints "the champion is a gen-0 variant:
no bred child won": a CONFIRMED verdict then means the variant beat the seed, not that breeding won.

## Confirm power

On 0/1 cases a small confirm set detects only large effects. `split` sizes the confirm set and
prints its minimum detectable effect (MDE), for a paired difference at alpha 0.05 two-sided, power
0.8, per-case difference SD 0.5 assumed: MDE = 2.80 × 0.5 / √n. `confirm` prints it again with the
observed SD.

| Confirm cases | 12 | 23 | 40 | 60 | 100 |
|---|---|---|---|---|---|
| MDE | 0.40 | 0.29 | 0.22 | 0.18 | 0.14 |

Without `--confirm`, `split` takes 60 cases, or what `--mde X` needs, as far as the pool allows,
and warns when the pool leaves fewer. Ask the test builder for enough cases. A confirm set that
decided one run is a used set; the next run needs fresh confirm cases from a fresh test builder.

## Ceiling and noise

- CEILING: the top two both score ≥ 0.95 on the slice. Ask the user whether quality is enough. If
  so, the rest is a cost search. If not, start a fresh test builder for 10+ harder cases of a new
  kind, in a new run.
- A gain smaller than `max(epsilon, 1 / slice_n)` is noise (on a 32-case slice, `1/32 = 0.031` > `0.02`, so a single noisy case flip does not count as improvement).

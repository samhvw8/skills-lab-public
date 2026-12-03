---
name: evolve
description: >-
  Improve any artifact by natural selection over generations: an agent skill or
  prompt, code with a measurable goal, or a document, config, plan or rule set.
  Seeds a population of variants that differ in kind (different models and
  strategies), each with a GENOME table of its traits; a separate test builder
  writes cases, the variants are scored on disjoint held-out slices by scripts or
  a blind judge, with damped cost and hidden checks in the fitness; the top-k plus
  a novelty slot survive, crossover, mutation and ablation breed the next
  generation, and the champion must beat the seed once, on a sealed confirm set,
  after the run stops. Use when the user says evolve, natural selection, breed
  variants, genetic or evolutionary search, "let them compete over generations",
  or when one-shot attempts keep overfitting to the examples. Not for one answer
  to one task (arena), a brainstorm (council, heavy-think), or an artifact that
  cannot be tested on cases.
argument-hint: "[--pop N] [--gens G] [--budget CALLS] <artifact path or description> [goal]"
---

# evolve

Variants of one artifact compete on cases they never saw. The fittest survive, swap genes, mutate
and shed genes. The loop runs until gains stop. Then a sealed set confirms the champion, once. You
are the orchestrator: you never write a variant, a case or a verdict.

What the user typed after the skill name: `$ARGUMENTS`
If blank or literal `$ARGUMENTS`, take the target from the user's message.

## The tool and its walls

All bookkeeping goes through one stdlib script. `EVO` below means:

```bash
python3 <this skill's folder>/scripts/evo.py      # Claude Code: "$CLAUDE_SKILL_DIR/scripts/evo.py"
```

`EVO init` prints three paths. Keep them in your own notes:

| Name | What | Who may know it |
|---|---|---|
| `RUN` | run folder: ledger, train set, variants, results | everyone you brief |
| `SEALED` | held-out slices, confirm set, case pool, judge keys (outside RUN) | you, runners, the test builder, judges |
| `LEASE` | the orchestrator's key (outside RUN) | you only; never in a brief |

The script enforces these walls in code. Do not work around them:

- Every command that changes the ledger needs `--lease $LEASE` (or `EVO_LEASE`). Without it: exit 3.
  A subagent that inherits your task cannot register variants, score, select or confirm.
- Every command checks the SHA-256 locks first. A changed locked file stops it (exit 2).
- A selected generation is closed. After a stop, nothing can be added, scored or selected.
- The confirm set opens only after the stop, once: champion vs seed, plus one pre-declared comparison.
- Runners strip `EVO_*`, `TMUX*`, `TERMCTL_*`, `HC_*` and iTerm session variables, and run in an empty folder.

Lost context? Run `EVO status --dir RUN` and `EVO lineage --dir RUN`, then continue.

## Roles: keep them apart

| Role | Sees | Never sees | Writes |
|---|---|---|---|
| Orchestrator (you) | everything | - | `brief.md`, `fitness.md`, ledger commands |
| Test builder | `brief.md`, `fitness.md` | any variant | `SEALED/cases.jsonl`, the scorer |
| Author | `brief.md`, train set, the seed | SEALED, other authors' gen-0 work | one variant + `GENOME.md` |
| Runner | one variant, case inputs | expected outputs, genomes, other variants | outputs |
| Judge | a packet from `EVO judge-pack` | variant ids, genomes, authors | per-case scores |
| Breeder | parents, genomes, `EVO feedback` | SEALED | one child + `GENOME.md` |

One agent never holds two roles in one run. Start every brief with the header in
`references/roles-and-prompts.md#header`. The header is a reminder; the lease is the wall.

## Step 0: size it and say the cost

Defaults: population 4 (seed + 3 authors), 2 breeding generations, 3 children per generation
(crossover, mutation, ablation), k=2 survivors + 1 novelty slot.

1. Estimate calls with the formula in `references/harness.md#cost`.
2. State the size and the call count in one line, then start. Fired on its own? Ask once first.
3. `EVO init --dir RUN --name <name> --kind <code|prompt|skill|doc|config> --budget-calls <N> --max-gens 2 --hidden-checks <c1,c2>`.

## Step 1: write the contract

Write `RUN/brief.md` (artifact, goal in the user's words, constraints, what must not change, seed
path) and `SEALED/fitness.md` (per-case score 0..1, hidden checks, cost measure): authors get the goal,
not the scorer. Prefer a script metric to a blind judge (`references/fitness-and-anti-overfit.md`).

## Step 2: build the bench, split, lock

1. Start one test builder (another model family when you can). It writes `SEALED/cases.jsonl`:
   at least 3 kinds with a `kind` field, harder than the user's examples, and enough cases for
   `train + confirm + slices x per-slice` (default 8 + 60 + 3 x 10 = 98; 60 confirm cases detect about 0.18).
2. Check 5 cases yourself; reject the bench if one is wrong. Remove public examples (what authors see) from the pool (`split --exclude <samples.jsonl> --auto-id`).
3. `EVO split --dir RUN --cases SEALED/cases.jsonl --train 8 --slices 3 --per-slice 10 --stratify kind`.
   Slices are disjoint and stratified; slice `G mod S` for generation G; S = max-gens + 1. Confirm takes
   60 cases (or `--mde X`) as the pool allows; `split` prints the minimum detectable effect.
4. `EVO lock --dir RUN SEALED/score.py SEALED/fitness.md` for the scorer and the contract.

## Step 3: seed a diverse population (generation 0)

1. `EVO add --id seed --gen 0 --op seed --artifact <path> --cost <c>` (`--artifact` is required). The seed
   is the control, scored on every slice. No artifact yet? An author writes the simplest working one. Its cost is the baseline unless
   `init --cost-baseline`; on a STUB SEED warning, redo gen 0 with `--cost-baseline <median gen-0 cost>`.
2. Start P-1 authors in parallel, each with another model or strategy card (`references/genome-and-operators.md#seeding`).
3. Each writes `RUN/variants/<id>/`: the artifact and `GENOME.md` (states ON, OFF, CHANGED, NEW only).
4. `EVO add --id <id> --gen 0 --op author --author <model> --genome ... --artifact ... --cost <c>`.

## Step 4: evaluate generation G

1. Run every new variant on train and on slice G, and every survivor of G-1 and the seed on slice G.
   `select` refuses to rank until all of them have a slice-G score.
2. Run it the way it runs in real use:
   - Code: `EVO run-py --artifact f.py --func name --cases <set> --out res.json` (one process per case).
   - Prompt: `EVO run-prompt --artifact p.md --cases <set> --out out.json --model <m>`, then the scorer.
   - Skill or doc: a runner agent per variant (`references/roles-and-prompts.md#runner`).
   - No script can score: `EVO judge-pack`, a blind judge, `EVO judge-unpack`.
3. `EVO score --id <id> --set train|select --gen G --results res.json [--hidden h.json] [--outputs train_out.json] --cost <c>`.
   With hidden checks, `--hidden` is required; a missing or failed check scores that case 0. `--outputs` is train-only (refused on select/confirm).
4. `EVO leak --id <id> --artifact <path>` for each new variant.

## Step 5: select

`EVO select --dir RUN --gen G`. Do not pick by hand.

- Fitness = mean slice score − λ × min(2, log2(1 + cost / baseline)). Equal fitness: cheaper first.
- Rejected: BELOW_CONTROL (the Wilson 95% upper bound of the slice mean is below the seed's mean on
  the same slice), LEAK, HIDDEN_FAIL. A train gap is no flag: authors see the train labels.
- Top k survive. The novelty slot ranks by Pareto wins, then **behavioural distance** (case disagreement),
  then content distance, among variants beating the seed (or non-seed Pareto specialists when seed is elite).
- CEILING: the top two both score ≥ 0.95. Add harder cases or call the rest a cost search.
- Improvement requires beating elders by `max(ε, 1/slice_n)` (above one-case slice noise). `select` refuses
  unregistered folders in `RUN/variants/` (`--force` logs it) and prints a non-seed-first breeding plan.
- After gen 0, run `EVO declare --second gen0-best`: confirm will also test the champion against it.

## Step 6: breed generation G+1

One breeder per child (`references/roles-and-prompts.md#breeder`). Default: crossover of top non-seed elite
× most behaviourally complementary survivor, reflective mutation of top non-seed elite, ablation of costliest.

- Breeders get `EVO feedback --id <parent> --gen G` (`--vs <p2>` for crossover) verbatim: train failures
  with visible train outputs, train kind counts, coarse hidden mean, and pooled kind rates when train is solved (or ≥ 0.90 on ≥ 20 cases). Never write a digest.
- `EVO add --op crossover|mutation|ablate --parents a,b`. Each gene's `from` names a parent, `mutation`
  or `-`. Ablation: genes go OFF only, kept genes are written ON. `add` rejects a clone of any artifact.

## Step 7: loop and stop

Go back to Step 4 with G+1. Tell the user one line per generation ("Gen 1: champion a1, 0.94 held-out").
Stops: plateau (2 generations, no child beats its elders by ε), max-gens, budget, or `EVO stop --reason`.

## Step 8: confirm, once

1. Run the champion, the seed and the declared gen-0 best on `SEALED/confirm.jsonl` with fresh runners.
2. `EVO score --set confirm ...` for each, then `EVO confirm --dir RUN --a <champion> --b seed`.
3. Verdicts: CONFIRMED (cost-adjusted paired bootstrap CI above 0), NULL, WORSE, HIDDEN_FAIL, OVERFIT_DROP
   (champion − seed fell by over 0.15 from held-out to confirm). It also prints the second comparison and
   the minimum detectable effect. Ship only CONFIRMED.

## Step 9: report

`EVO lineage --dir RUN --out RUN/LINEAGE.md` and `EVO genes --dir RUN`. Then tell the user, in order:

1. The verdict and the confirm numbers, on the first line.
2. The champion's path, and the genes that carried the win (gene provenance table).
3. What was rejected, and why.
4. Calls spent, models used, and whether the run had one model family.

Do not apply the champion over the user's file. Ask first.

## Rules

- Fitness counts only cases the variant's author never saw. Train scores only guide breeders.
- Never compare scores taken on different slices: re-score survivors on every slice.
- A missing output scores 0. A failed judge is re-run once on a new pack, never replaced by your opinion.
- A variant that wins by gaming the scorer is rejected even with the top score
  (`references/fitness-and-anti-overfit.md#goodhart`).
- Agents write only inside their own `RUN/variants/<id>/`. Between phases, audit them with the
  harness's check (`references/harness.md#phase-audit`) and stop any agent past its step.
- Sealed paths stay out of every brief, yours included: subagents can read their parent's brief.

## References

- `references/fitness-and-anti-overfit.md`: cases, scorers, hidden checks, cost, slices, Goodhart, confirm.
- `references/genome-and-operators.md`: the GENOME table, seeding, selection, crossover, mutation, ablation.
- `references/roles-and-prompts.md`: the header and the brief for each role.
- `references/harness.md`: Claude Code, omp, agy, agent-ops; models; cost formula; files.

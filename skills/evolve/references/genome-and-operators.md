# Genome and operators

## The GENOME table

Every variant ships `GENOME.md` beside the artifact.

```markdown
| gene | state | from | why |
|---|---|---|---|
| hidden-checks | ON | seed | a judge the worker cannot see |
| population-search | OFF | A | costs 3x calls; no gain on train |
| ratchet | CHANGED | B | revert only on a broken check |
| boundary-ask | NEW | mutation | ask before a language switch |
```

- The header must be exactly `gene | state | from | why`.
- `state` is ON, OFF, CHANGED or NEW. `EVO add` rejects anything else (KEEP, INHERITED, MODIFIED).
- `from`: for a bred child, a parent id, `mutation` or `-`; `add` rejects any other value.
- `gene`: short kebab-case, named by mechanism (`deterministic-tie-break`, not `be-accurate`).
  Reuse names from `RUN/genes.md`. Keep 5 to 12 genes.

A gene is a unit a breeder can switch on or off without rewriting the rest: a step, a rule, a
check, an output format, an algorithm choice, a section. A whole rewrite is not a gene.

**Provenance.** `EVO add` infers which parent gave each gene, checks it against `from`, and warns
on a mismatch (a gene declared from a parent that lacks it, or NEW but already carried). The
lineage log prints both. `EVO genes` writes `RUN/genes.md`: every gene, who had it first, who
carries it now. Breeders read it, so a gene lost in generation 1 can come back later.

## Seeding

Diversity of kind is the point. Each author gets a model and a strategy card, no two the same pair:

| Card | Bias | Trade-off |
|---|---|---|
| Lean | fewest moving parts | cheapest; may miss rare cases |
| Formal | schemas, invariants, decision tables | consistent; longer |
| Pipeline | explicit stages (parse, normalise, validate, emit) | handles complex inputs |
| Guard-first | starts from failure modes and hostile inputs | strong on hidden checks |
| Invert | changes the representation (table, state machine, checklist) | breaks local optima |
| Borrow | ports a method from another field | high variance |

Model families: Claude (Haiku, Sonnet, Opus), Gemini via agy, GPT via codex, open weights via omp.
Tell each author its card only. AlphaEvolve and Promptbreeder both credit a varied generator.

## Selection (what `EVO select` does)

1. Gate: drop LEAK, BELOW_CONTROL and HIDDEN_FAIL (`fitness-and-anti-overfit.md#the-selection-gate-below_control`).
2. Rank by fitness; equal fitness, cheaper first.
3. Top k survive (default 2), elders included (elitism). Elders compete on the same slice because
   they are re-scored on it.
4. Novelty slot (default 1): among the rest that beat the seed (no seed: ≥ 0.75 × top; if the seed
   itself took an elite slot on a cost tie, non-seed Pareto specialists ≥ 0.75 × top also qualify),
   rank by Pareto wins over all survivors, then **behavioural distance** (mean case-outcome disagreement),
   then content distance, then fitness.
5. Champion: the top eligible variant. None eligible: the run champion stays the last one.
6. Improved: a child of this generation beat the best elder by `max(ε, 1 / slice_n)` (above 1-case noise).

## Breeding plan

`select` prints it. For P = 4 with k = 2 (`E` = top non-seed survivor, `D` = most behaviourally
complementary survivor, ranked by case wins over `E` then behavioural distance):

| Child | Operator | Recipe |
|---|---|---|
| x | crossover | E × D, gene by gene using `EVO feedback --id E --vs D` (below) |
| m | mutation (reflective) | E, fixing the train failures and `train_failure_outputs` in `EVO feedback` |
| a | ablate | the costliest non-seed survivor with 1 or 2 genes switched OFF |
| w | mutation (wildcard), when P ≥ 5 | D re-written by another model or representation |

Skip crossover when the parents barely differ (content distance < 0.25 OR behavioural distance < 0.05,
with 0 cases where D beats E); use a wildcard mutation instead. `select` applies both rules and prints both distances.

**Content distance.** 1 − (shared word 3-grams / the 3-grams of the smaller artifact). A child whose
text holds all of a parent's text is at 0. Gene names are not used when both artifacts are on disk:
different authors name the same trait differently, so a name-based distance of 0.85 hid a crossover
that only copied its other parent (bench-prompt run, B/g2x). Without both artifacts, `select` falls
back to the Jaccard distance of present gene names.

**Clones.** `add` rejects a bred child whose artifact has the same content hash as any registered
variant. A clone takes a child slot and adds nothing; breed it again or skip the child.

**Missing children.** `select` refuses to rank while `RUN/variants/` holds a folder that no ledger
variant points to (a child bred but not registered, for example after `add` refused its GENOME).
Register it, or pass `--force` to rank without it; the event is logged and the folder is not
reported again. A planned child with no folder at all only gets a warning.

## Crossover

1. Read both artifacts and both GENOME tables.
2. Take each gene from the higher-scoring parent, unless the other parent's version explains a
   train case the first one fails.
3. Two genes that contradict (two output formats) cannot both be ON. Pick one, say why.
4. Write one coherent artifact, not two halves.
5. Every gene's `from` names its parent.

## Mutation

| Type | When | What |
|---|---|---|
| Reflective | the parent fails train cases | fix the cause of the failures in `EVO feedback` (GEPA) |
| Cross-model | the population converges | another model family re-writes the parent from its genome |
| Hypermutation | one generation of plateau | change 2 to 3 genes, or re-seed a slot with a fresh author |
| Lamarckian | a runner found a good answer the artifact did not prescribe | write it back into the artifact |

## Ablation

`--op ablate` with exactly one parent. The child may only switch the parent's genes OFF: no NEW, no
CHANGED, no gene the parent lacks, and at least one gene cut. **Write every kept gene as ON**, with
`from` = the parent, whatever the parent's own state was (a gen-0 parent's genes are often NEW or
CHANGED). `add` also accepts a kept gene that repeats the parent's own NEW or CHANGED label and
stores it as ON; a label that differs from the parent's (ON to CHANGED) is a change and is refused.
Keep the child when fitness holds at lower cost. This is how a verbose stepping stone becomes a lean champion.

## Islands (optional, P ≥ 8)

Split the population into 2 islands that breed apart. Every 2 generations, copy each champion
across. Below 8, the novelty slot is enough.

# skills-lab-public

Agent skills for coding agents (Claude Code, and other harnesses that read `SKILL.md`).
Each skill is tested before publication, and the table below states what is and is not shown.

| Skill | What it does | Tested state |
|---|---|---|
| [`be-delusional`](skills/be-delusional/SKILL.md) | Pushes a measurable ask to its 10x-100x or zero-defect extreme. It escalates the target, locks the oracle files by SHA-256, climbs a 5-rung ladder (trim waste, remove repeated work, change the algorithm, change the representation, invert the problem), and may not give up without a proven wall. With no concrete ask, it proposes targets and waits | Passed every hidden check on 8 sealed tasks. Several heavier variants did not beat this one |
| [`evolve`](skills/evolve/SKILL.md) | Improves an artifact (a prompt, a skill, code, a document) by natural selection: a population of variants, sealed held-out slices, selection, crossover, mutation and ablation, and one sealed confirm run | Beats a weak seed on sealed cases. Breeding has not yet beaten the best first-generation author in 3 runs, so treat the breeding step as unproven |
| [`reframe-blue`](skills/reframe-blue/SKILL.md) | Reframes rough, offensive, or red-team-worded security descriptions into clean defensive (blue-team) engineering vocabulary: teaches 8–12 defensive terms, borrows from neighboring assurance fields, surfaces defensive blind spots, and rewrites the brief with zero offensive or red-team wording | Passed structure/hygiene checks and beat baseline `reframe` on 2 offline security prompts (2/2 blind-judge wins, 0 offensive-term regex hits vs 15 and 13) |

## Install

With [ccp](https://github.com/samhvw8/claude-code-profile):

```bash
ccp install samhvw8/skills-lab-public skills/be-delusional --link .
```

Without ccp, copy a skill folder into your agent's skills directory:

```bash
git clone https://github.com/samhvw8/skills-lab-public
cp -R skills-lab-public/skills/be-delusional ~/.claude/skills/
```

All skills need only Python 3 (standard library).

## Use

- `be-delusional`: say "be delusional: make the import 100x faster", or just "be delusional" to get a list of targets to pick from.
- `evolve`: say "evolve this prompt" with a way to score it. Read the cost note in its Step 0 first: one run makes many scorer calls.
- `reframe-blue`: invoke `/reframe-blue` or ask to reframe an attack-oriented or informally worded security brief into defensive blue-team language.

## Tests

```bash
mise run test
```

## License

MIT

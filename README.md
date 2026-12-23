# skills-lab-public

Agent skills for coding agents (Claude Code, and other harnesses that read `SKILL.md`).
Each skill is tested before publication, and the table below states what is and is not shown.

| Skill | What it does | Tested state |
|---|---|---|
| [`be-delusional`](skills/be-delusional/SKILL.md) | Pushes a measurable ask to its 10x-100x or zero-defect extreme. It escalates the target, locks the oracle files by SHA-256, climbs a 5-rung ladder (trim waste, remove repeated work, change the algorithm, change the representation, invert the problem), and may not give up without a proven wall. With no concrete ask, it proposes targets and waits | Passed every hidden check on 8 sealed tasks. Several heavier variants did not beat this one |
| [`evolve`](skills/evolve/SKILL.md) | Improves an artifact (a prompt, a skill, code, a document) by natural selection: a population of variants, sealed held-out slices, selection, crossover, mutation and ablation, and one sealed confirm run | Beats a weak seed on sealed cases. Breeding has not yet beaten the best first-generation author in 3 runs, so treat the breeding step as unproven |
| [`reframe-as`](skills/reframe-as/SKILL.md) | Reframes code, architecture, or a rough brief into a named expert lens (such as blue team, SRE, compliance, or safety engineering), teaches 8–12 checkable terms anchored to symbols when code is present, retires source-lens words from prose, and rewrites the brief | Passed structure/hygiene checks and 3 offline evals (0 prose offensive hits vs 15 in baseline, 2/2 blind-judge wins vs baseline `reframe`, plus code-anchored blue-team and SRE runs) |
| [`attention-architecture`](skills/attention-architecture/SKILL.md) | Guides writing and reviewing content that must win and hold attention (hooks, landing and pricing pages, product UI copy, video/podcast scripts, posters, comics, slides) with evidence grades, compliance floors, and optional bundled `hook_scorer.py` | Structure, reference links, bundled `hook_scorer.py` CLI, and public-tree hygiene verified by `mise run test` |
| [`interaction-craft`](skills/interaction-craft/SKILL.md) | Guides designing, auditing, and implementing interactive UI/UX mechanics (FFitts/Steering/latency JNDs, classic HCI/Gestalt/`H1–H10`, forms/CJK/IME, zero-jump controls, mobile touch, AI streaming/approval gates, 5-tier ethical friction) | Blind judge 3/3 (6/6 order-agreed) on initial authoring; classic HCI, modern mobile, and AI expansion verified by structure/hygiene tests and pending fresh blind eval |

## Install

With [hordo](https://github.com/samhvw8/harness-ordo):

```bash
hordo install samhvw8/skills-lab-public skills/be-delusional --link .
```

Without hordo, copy a skill folder into your agent's skills directory:

```bash
git clone https://github.com/samhvw8/skills-lab-public
cp -R skills-lab-public/skills/be-delusional ~/.claude/skills/
```

All skills need only Python 3 (standard library).

## Use

- `be-delusional`: say "be delusional: make the import 100x faster", or just "be delusional" to get a list of targets to pick from.
- `evolve`: say "evolve this prompt" with a way to score it. Read the cost note in its Step 0 first: one run makes many scorer calls.
- `reframe-as`: invoke `/reframe-as` or ask to reframe code or a brief in a named lens (for example `"Reframe as blue team: ..."` or `"Reframe as SRE: ..."`).
- `attention-architecture`: ask to write or audit hooks, headlines, landing/pricing pages, product copy, scripts, thumbnails, or slides.
- `interaction-craft`: ask to build or audit interactive flows, forms, modals, menus, checkouts, mobile touch layouts, CJK/IME inputs, streaming AI UIs, or destructive confirmations.

## Tests

```bash
mise run test
```

## License

MIT

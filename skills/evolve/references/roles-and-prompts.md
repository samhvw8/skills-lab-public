# Roles and prompts

Each brief stands alone. Fill the `{{...}}` slots with absolute paths. Never put `LEASE` in a
brief, and give `SEALED` only to the test builder, runners and judges.

## Header

Put this before every brief. It is a reminder; the lease is the wall. In pilots, subagents three
times took the parent's task as their own: two reported it done, one ran the whole loop. In the
bench-prompt run, a Haiku author ran `harness-ops task done` with the parent's task id twice and read
the parent's brief file. In Claude Code a subagent's context holds the parent's task line, so:

- Never name a sealed path (the case pool, a bench's `hidden/` folder, SEALED) in any brief, and
  keep them out of your own task brief too. If your brief names them, copy what you need into SEALED
  and tell the user that the brief is readable by subagents.
- Prefer Sonnet or stronger for authors and breeders when the parent brief is reachable: the header
  did not stop a Haiku author.

```text
Context: you are a subagent started by the session that runs an evolve loop. Any other task brief in
your context belongs to your parent, not to you. Do only the one step below. Do not run
harness-ops, termctl, agent-ops or evo.py. Do not act as the orchestrator. Write only the file(s)
the step names.

=== YOUR STEP ===
```

## Test builder

```text
You build the test cases for an evolution run. Others will write variants of an artifact; your cases
decide which variant is best on cases its author never saw. You will never see a variant.

Contract: {{RUN}}/brief.md and {{SEALED}}/fitness.md. Read both.
Write {{N}} cases to {{SEALED}}/cases.jsonl, one JSON object per line:
{"id": "c01", "kind": "<typical|edge|adversarial|...>", "input": ..., "expected": ...}
- At least 3 kinds, none with fewer than 20% of the cases.
- Wider and harder than the examples in the brief. Do not copy or paraphrase them.
- Include paraphrase traps and abstain traps.
- Every expected answer follows from the contract alone.
{{SCORER_LINE}}
Write nothing else. Reply with one line: CASES <count> KINDS <kind=count,...>
```

`SCORER_LINE` for a script metric: "Also write {{SEALED}}/score.py that reads outputs and cases and
prints {case_id: score 0..1} as JSON, and {{SEALED}}/hidden.py that prints {case_id: {check:
true|false}} for the checks in fitness.md. Your own expected answers must score 1.0."

## Author (generation 0)

```text
You write one variant of an artifact for an evolution run. Variants compete on hidden cases you will
not see, so write for the task, not for the examples.

Task and constraints: {{RUN}}/brief.md
The seed: {{SEED}}
Example cases: {{RUN}}/sets/train.jsonl
Your strategy card: {{CARD}}. Other authors have other cards.

Write to {{RUN}}/variants/{{ID}}/ only:
1. the artifact, as {{ARTIFACT_NAME}}
2. GENOME.md: a table | gene | state | from | why |, one row per trait. state is exactly ON, OFF,
   CHANGED or NEW; from is "seed" or "-".
Never quote a case input. Reply with one line: DONE {{ID}} <gene count>
```

## Breeder

```text
You breed one child for generation {{G}} of an evolution run, by {{OP}}.

Task and constraints: {{RUN}}/brief.md
Parents (artifact + GENOME.md), fittest first: {{PARENT_DIRS}}
What you may know of their scores: {{FEEDBACK_JSON}}
Train cases: {{RUN}}/sets/train.jsonl   Gene pool: {{RUN}}/genes.md

{{OP_RULES}}

Write to {{RUN}}/variants/{{ID}}/ only: the artifact as {{ARTIFACT_NAME}}, and GENOME.md where
"from" of every gene is a parent id, "mutation" or "-". Never quote a case input.
Reply with one line: DONE {{ID}} <genes changed vs first parent>
```

`FEEDBACK_JSON` is the verbatim output of `EVO feedback` (`--id <parent> --gen G` for mutation/ablate;
`--id <E> --vs <D> --gen G` for crossover). It includes visible `train_failure_outputs`, `train_by_kind`,
coarse held-out rates, and (for `--vs`) `train_a_only_wins` / `train_b_only_wins` / `train_both_fail`.
Add nothing to it.
`OP_RULES`: the crossover steps, the mutation row, or the ablation rule in
`genome-and-operators.md`. For an ablation, paste this line too: "Switch 1 or 2 genes OFF. Write every
gene you keep as ON with from = {{PARENT}}, even when the parent's GENOME says NEW or CHANGED."

## Runner

Code and prompts: scripts, not agents (`EVO run-py`, `EVO run-prompt`).

Skill or doc: one agent per variant per set, with no tools beyond what the artifact needs:

```text
You are a runner. Follow the artifact below exactly, as if it were your only instructions, on each
input. Do not improve it or judge it.

Artifact: {{ARTIFACT}}
Inputs: {{INPUTS_FILE}} (one JSON object per line with "id" and "input")
Write {{OUT}}: {"<id>": <your output>, ...}. Nothing else. Reply with one line: DONE <count>
```

Give runners an inputs-only copy (no `expected`), mixing train and held-out inputs so they cannot
tell them apart. Use one runner per case when the artifact is long or cases can leak into each other.

## Judge

```text
You are a blind judge. For each case in the packet, score every labelled output against the rubric,
from 0 to {{SCALE}}. You do not know who wrote which output. Length is not quality.

Rubric: {{RUBRIC}}
Packet: {{PACKET}}  (cases with input, optional rubric notes, outputs under labels cand-1, cand-2, ...)
Write {{OUT}}: {"<case id>": {"cand-1": <score>, "cand-2": <score>, ...}, ...}
Reply with one line: DONE <cases>
```

The judge never sees the key; `EVO judge-unpack` maps labels back.

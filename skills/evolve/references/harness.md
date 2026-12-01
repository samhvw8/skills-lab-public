# Running it in a harness

The skill names roles; this file maps them to tools. All agents are fresh: one brief, one reply line.
State is on disk, so a restarted orchestrator resumes from `RUN/evo.json`.

## The script path

`EVO` is `python3 <skill folder>/scripts/evo.py`. In Claude Code the folder is
`$CLAUDE_SKILL_DIR`. In omp, agy and codex, use the absolute path where the skill is installed.

## Spawning

| Harness | One agent | Several | Model |
|---|---|---|---|
| Claude Code | `Agent`, `subagent_type: general-purpose` | several `Agent` calls in one message | `model: haiku/sonnet/opus` |
| omp | `task` | `tasks[]`, or `workpool()` in `eval` | `@smol`, `@slow` |
| agy | `invoke_subagent` (`TypeName: "self"`, `Model: "inherit"`) | several calls | Gemini (inherit / Flash / Pro) |
| other family | agent-ops session: `harness-ops spawn <harness> --cwd RUN --label <id> --prompt-file <brief>` | one per variant | agy, codex, omp |

Run at most 4 to 6 agents at once, as a rolling pool. Use agent-ops sessions only for another model
family; close each when its job is done. A one-family run is valid; say so in the report.

**agy terminal sandbox note:** inside agy's macOS terminal sandbox, `evo.py` ledger/split/select/confirm
commands run sandboxed, while `evo.py run-prompt` (which calls `claude -p` over the network/keychain) and
`harness-ops` fail inside the sandbox (`Not logged in · Please run /login` or AppleEvents `-600`). Isolate
only the `run-prompt` / runner CLI and `harness-ops` calls with `BypassSandbox: true`; keep all ledger and
local scoring steps sandboxed.

## Subagent safety

Prose briefs did not stop pilots' subagents from acting as the orchestrator. The walls in code:

1. **Lease.** Ledger commands need `LEASE`, which lives outside RUN and is never briefed.
2. **State machine.** Closed generations, stop-then-confirm-once, champion-vs-seed only.
3. **Sealed folder.** Held-out slices, confirm set, case pool, judge keys and packets live outside RUN.
4. **Scrubbed runners.** `run-py` and `run-prompt` run each case in an empty temporary folder with
   `EVO_*`, `TMUX*`, `TERMCTL_*`, `HC_*`, `HARNESS_OPS*` and iTerm session variables removed.
   `run-prompt` passes `--tools ""`: no shell, no files.
5. **Phase audit.** Between phases, check that no agent still runs past its step, and stop it.
   The check depends on the harness (table below).

<a id="phase-audit"></a>

| Harness | Phase audit | Not this |
|---|---|---|
| Claude Code | the Agent task notifications: each background `Agent` call reports when it ends; a foreground call returns its result. Count started vs reported. | `ListAgents`: it lists peer sessions, not in-process subagents |
| omp | the task list of the `task` tool (named tasks and their state) | - |
| agy | the subagent results of `invoke_subagent` | - |
| agent-ops sessions | `harness-ops task ls` and `harness-ops ls` | - |

6. **Your own brief.** Subagents can read the task line and the brief file that started you. Keep
   sealed paths out of every brief, your own included (`roles-and-prompts.md#header`).

Limits: every agent runs as your OS user, so a deliberate agent that searches the disk can find the
lease file. The lease stops a confused agent that runs ledger commands, not an attacker. For
`harness-ops task done` from a child, the fix belongs in termctl (reject a caller that is not the
task's pane); it is outside this skill. Note: a termctl change with a per-task key for `task done`
exists on an unreleased branch; until it ships, the header and the audit above are the only guard.

## Plain model calls for prompt runners

`EVO run-prompt` runs, per case:
`claude -p --setting-sources "" --strict-mcp-config --model <m> --system-prompt-file <prompt> --tools "" --no-session-persistence --disable-slash-commands -- <input>`.
With settings off, no CLAUDE.md, hooks or MCP servers reach the call; `--disable-slash-commands --`
prevents inputs starting with `/` or `-` from being parsed as commands or flags. `--bare` needs an API
key, so it is not the default. `--cmd` takes another CLI with the same `{artifact}`, `{model}`, `{input}` slots.

## Model tiers

| Role | Tier | Why |
|---|---|---|
| Test builder | strong | wrong expected answers poison every generation |
| Authors (gen 0) | a mix: fast and strong, two families if you can | diversity of kind |
| Breeders | strong for crossover; fast for ablate and reflective | crossover needs judgment |
| Runner | the model the artifact runs on in real use | fitness must match real use |
| Judge | strong, another family than most authors | blind spots are per family |

## Cost

```text
calls = 1 (builder) + (P - 1) (authors)
      + G x C (breeders; C children per generation)
      + R x (P + G x C + G x (k + 1)) (runners; survivors and the seed re-run on each slice)
      + J x (G + 1) (judges per generation, if judged)
      + 3 (confirm runners: champion, seed, declared gen-0 best) + 1 (confirm judge, if judged)
```

Code and config: runners and judges are scripts, R = J = 0. Example: a prompt with script scoring,
P = 4, G = 2, C = 3, k = 2, R = 1, J = 0: 1 + 3 + 6 + (4 + 6 + 6) + 3 = 29. `run-prompt` model calls
are per case and not in this count; report them as tokens.

## Files

```text
RUN/                       authors may read this
  evo.json                 ledger (EVO only)
  brief.md                 the contract (goal, constraints)
  genes.md                 gene pool
  sets/train.jsonl         visible cases
  variants/<id>/           artifact + GENOME.md
  results/                 per-case score files fed to EVO score
  LINEAGE.md               EVO lineage output
SEALED/  ($EVO_HOME/sealed/<run id>, mode 700)
  cases.jsonl fitness.md score.py hidden.py
  heldout-g0..gS-1.jsonl confirm.jsonl
  judge/packet-*.json judge/key-*.json
$EVO_HOME/leases/<run id>-<random>.lease   (mode 600; orchestrator only)
```

`EVO_HOME` defaults to `~/.cache/evolve`.

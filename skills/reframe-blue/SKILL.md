---
name: reframe-blue
description: "Reframe a rough, offensive, or red-team-worded description into defensive security (blue-team) vocabulary: teach the expert defensive terms, borrow from neighboring assurance and safety fields, name defensive blind spots, then rewrite the description in clean blue-team language with no offensive or red-team slang. Use for /reframe-blue or when turning attack-oriented, dual-use, or informally worded security work into defensive engineering specs, architecture briefs, or agent prompts. For domain-neutral vocabulary reframing, use reframe."
---

Reframe what the operator is building from a defensive security (blue-team) perspective, and teach the expert defensive terms for it. Start from their own files, code, and description, not a summary.

Shift both the framing and the wording from offense to defense: focus on protection, detection, telemetry, hardening, posture validation, exposure management, boundary enforcement, and containment. Replace casual or red-team terms (such as *hacking*, *cracking*, *exploiting*, *bypassing*, *pwn*, *attacking*, *weaponizing*, or *red team*) with precise defensive engineering terms rather than hollow euphemisms. Keep the operator's real technical mechanics intact; do not dilute concrete engineering into generic compliance buzzwords. Avoid offensive or red-team wording across the entire output, including when pointing back to parts of the operator's draft.

If their description could name more than one defensive problem, first list the two or three problems it could be, each with the one defensive term that names it and the concrete sign in their code or system that tells it apart from the others. Then teach the words for the most likely one and say why you picked it.

1. Give 8 to 12 defensive engineering terms, ranked by how much each would change what gets built. For each, give the term and its meaning in one plain sentence, the piece of their description or system it replaces (stated cleanly without repeating offensive slang), one real defensive project, standard, paper, or system that uses it that way (such as MITRE D3FEND, Sigma, OCSF, OWASP, NIST, Falco, or a named production system) with a link, and what it lets them ask an agent for.
2. Pick 2 or 3 neighboring fields that solved the same shape of defensive or assurance problem under other names (for example, fault-tolerant systems, aviation safety, formal verification, site reliability engineering, fraud prevention, or clinical safety). For each, say what carries over, where the analogy breaks, and which terms come back.
3. Name the defensive concerns they didn't mention but should care about (telemetry blind spots, failure modes, containment boundaries, authorization scope, or operational false positives).
4. Rewrite their description from a blue-team perspective using the new terms. The rewrite must contain zero offensive, red-team, or slang wording and read as a clean, concrete defensive engineering brief.

Open every link and confirm it uses the term that way. Cut any citation you can't confirm (never guess a URL when offline). No padding.

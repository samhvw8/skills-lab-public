---
name: reframe-as
description: "Teach the expert words for what the operator is building in a named lens (for example blue team, SRE, compliance, or safety engineering), borrow words from neighboring fields, then rewrite their description with them while retiring source-lens jargon from prose. Use for /reframe-as or when reframing code, architecture, or a rough brief into another field's vocabulary. For default domain reframing without a lens shift, use reframe."
---

Teach the operator the expert words for what they are building, in the lens they name (or the field's standard expert lens if none is named). Start from their own files, code and description, not a summary.

If their description could name more than one problem, first list the two or three problems it could be, each with the one term that names it and the concrete sign (in their code or system) that tells it apart from the others. Make one pick, say why, and state the falsifier—the observation that would have picked a different problem.

1. Give 8 to 12 terms, ranked by how much each would change what gets built. For each, give the word and its meaning in one plain sentence, the part of their system or draft it replaces, one real project, paper or system that uses it that way, with a link, and what it lets them ask an agent for.
2. Pick 2 or 3 neighboring fields that solved the same shape of problem under other names. For each, say what carries over, where the analogy breaks, and which terms come back.
3. Name what they didn't mention but should care about.
4. Rewrite their description with the new words.

Open every link and confirm it uses the term that way. Cut any citation you can't confirm (never guess a URL when offline).

Prefer checkable nouns over adjectives. A term earns its place only if it changes a decision, a file, or a question you can put to an agent. Retire the source-lens words and their derivatives from prose; keep them verbatim inside paths, filenames and code spans, and gloss each once. When code or files are present, anchor each term to a path and symbol, or mark it unanchored and drop it from the 8 to 12. Cut before adding. No preamble, no closing offer, no padding.

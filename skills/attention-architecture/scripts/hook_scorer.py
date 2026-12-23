#!/usr/bin/env python3
"""
hook_scorer.py — Quantitative Hook & Attention-Capture Diagnostic Engine
Trained and calibrated strictly on the Upworthy Research Archive Exploratory Set
(OSF jd64p / 3vqmp, 22,656 packages across 4,872 randomized A/B experiments)
before any inspection of the Holdout Set (OSF ynf3k).

Usage:
  python3 scripts/hook_scorer.py "Why 1 Coffee Shop Tried Making It Harder For People To Get Coffee"
  python3 scripts/hook_scorer.py --compare "Why 1 Coffee Shop Tried Making It Harder For People To Get Coffee" "Who's Really To Blame For The Ridiculous Amounts Of Trash We Produce?"
"""

import argparse
import json
import os
import re
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
WEIGHTS_PATH = os.path.join(SCRIPT_DIR, "locked_hook_weights.json")

ARCHETYPE_PATTERNS = {
    "H01_cataphoric_referent_delay": re.compile(
        r"\b(this (one|is|guy|woman|man|girl|boy|kid|video|photo|map|chart|letter|speech|moment|ad|commercial|song|experiment|trick)|here's (what|why|how|the)|the (reason|moment|one thing|truth about)|what (happens|happened) (when|next|after))\b",
        re.I,
    ),
    "H02_subitizable_quantified_focus": re.compile(
        r"\b([1-4]|one|two|three|four|single|first)\b", re.I
    ),
    "H03_temporal_causal_pivot": re.compile(
        r"\b(when (he|she|they|you|this|a|the)|until (he|she|they|you|it)|after (seeing|watching|hearing|reading|what)|seconds|minutes|hours|years old|moment|first time|watch (what|how|this))\b",
        re.I,
    ),
    "H04_human_protagonist_agency": re.compile(
        r"\b(he|she|his|her|him|they|their|them|woman|women|man|men|girl|boy|mom|dad|mother|father|kid|kids|child|children|teacher|doctor|cop|police|ceo|boss|stranger|couple|baby|guy)\b",
        re.I,
    ),
    "H05_negativity_threat_salience": re.compile(
        r"\b(worst|wrong|never|stop|hate|kill|die|dead|death|war|lie|lies|lying|fear|afraid|scary|terrifying|horrible|awful|terrible|tragic|sad|cry|crying|tears|broke|broken|destroy|shame|sick|racist|sexist|poverty|poor|starving|prison|crime|murder|abuse|toxic|dark|nightmare|disaster|fail|mistake|problem|danger|dangerous|ugly|pain|hurt)\b",
        re.I,
    ),
    "H06_expectation_violation_paradox": re.compile(
        r"\b(but|actually|instead|except|yet|turns out|opposite|not what|isn't|wasn't|aren't|doesn't|don't|didn't|won't|can't|couldn't|shouldn't|never)\b",
        re.I,
    ),
    "H07_two_clause_setup_twist": re.compile(
        r"[a-zA-Z0-9\"'](\.|\:|\s-\s|\s—\s)\s+[A-Z\"']"
    ),
    "H08_social_norm_counterconsensus": re.compile(
        r"\b(everyone|everybody|nobody|no one|most people|society|world|america|americans|media|news|secret|secrets|truth|real reason|myth|normal|actually)\b",
        re.I,
    ),
    "H09_sensory_artifact_anchor": re.compile(
        r"\b(video|photo|photos|picture|pictures|image|chart|map|graph|letter|note|sign|speech|interview|commercial|ad|film|movie|song|watch|look|see|hear|listen|show|shows|prove|proves)\b",
        re.I,
    ),
    "H10_high_arousal_awe_or_outrage": re.compile(
        r"\b(mind-blowing|blow your mind|jaw-dropping|unbelievable|shocking|stunning|breathtaking|brilliant|genius|hero|heroic|miracle|insane|outrageous|ridiculous|absurd|disgusting|heartbreaking|epic|incredible|amazing|perfect|powerful)\b",
        re.I,
    ),
    "H11_comparative_extremity_anchor": re.compile(
        r"\b(best|worst|most|least|biggest|smallest|greatest|first|last|only|ever|history|world's|entire|completely|totally|literally|every single)\b",
        re.I,
    ),
    "H12_conversational_bridge_stance": re.compile(
        r"(^(and|so|but|now|look|listen|wait|watch|here|this)\b|\b(i'm|i've|we're|you'll|you've|let's)\b)",
        re.I,
    ),
}

ALL_CAPS_RE = re.compile(r"\b[A-Z]{4,}\b")
DIALOGUE_QUOTE_RE = re.compile(r"['\"“”‘’].{4,}?['\"“”‘’]")
YES_NO_Q_RE = re.compile(
    r"^(do|does|did|are|is|was|were|can|could|would|will|should|have|has|had)\b.*\?$",
    re.I,
)


def load_locked_weights():
    if os.path.exists(WEIGHTS_PATH):
        with open(WEIGHTS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"weights_a2": {}, "token_log_odds": {}}


def tokenize(h):
    return re.findall(r"[a-z']+|[?!]", h.lower())


def extract_features(h):
    h_s = h.strip()
    words = re.findall(r"[a-zA-Z']+", h_s)
    nw = len(words)
    nc = len(h_s)
    feats = {
        "len_sweet": 1.0 if (65 <= nc <= 100) else (-1.0 if nc < 45 else (-0.4 if nc > 115 else 0.0)),
        "words_under_8": 1.0 if nw < 8 else 0.0,
        "has_question": 1.0 if h_s.endswith("?") else 0.0,
        "has_excl": 1.0 if "!" in h_s else 0.0,
        "has_all_caps": 1.0 if ALL_CAPS_RE.search(h_s) else 0.0,
        "has_digit": 1.0 if re.search(r"\d", h_s) else 0.0,
        "has_quote": 1.0 if DIALOGUE_QUOTE_RE.search(h_s) else 0.0,
        "yes_no_q": 1.0 if YES_NO_Q_RE.search(h_s) else 0.0,
        "front_deictic_bare": 1.0
        if (
            re.match(r"^(why|how|what|when|where)\b", h_s, re.I)
            and not ARCHETYPE_PATTERNS["H01_cataphoric_referent_delay"].search(h_s)
        )
        else 0.0,
    }
    for k, pat in ARCHETYPE_PATTERNS.items():
        feats[k] = 1.0 if pat.search(h_s) else 0.0
    return feats


def score_approach_1(h):
    f = extract_features(h)
    return (
        0.35 * f["len_sweet"]
        - 1.10 * f["words_under_8"]
        - 1.25 * f["has_question"]
        - 1.15 * f["has_excl"]
        - 0.65 * f["has_all_caps"]
        + 0.45 * f["has_digit"]
        + 0.10 * f["has_quote"]
    )


def score_approach_2(h, weights_a2):
    f = extract_features(h)
    return sum(weights_a2.get(k, 0.0) * v for k, v in f.items())


def score_approach_3(h, locked):
    weights_a2 = locked.get("weights_a2", {})
    tok_weights = locked.get("token_log_odds", {})
    f = extract_features(h)
    base = sum(weights_a2.get(k, 0.0) * v for k, v in f.items())
    n_arch = sum(1 for k in ARCHETYPE_PATTERNS if f.get(k, 0.0) > 0)
    synergy = 0.35 if (2 <= n_arch <= 4) else (-0.30 if n_arch == 0 else 0.15)
    ta = set(tokenize(h))
    wa = re.findall(r"[a-z']+", h.lower())
    ba = {f"{wa[i]}_{wa[i+1]}" for i in range(len(wa) - 1)}
    lex_score = sum(tok_weights.get(t, 0.0) for t in (ta | ba))
    return base + synergy + 0.85 * lex_score


def diagnose_hook(h, locked=None):
    if locked is None:
        locked = load_locked_weights()
    f = extract_features(h)
    s1 = score_approach_1(h)
    s2 = score_approach_2(h, locked["weights_a2"])
    s3 = score_approach_3(h, locked)
    active_archetypes = [k for k in ARCHETYPE_PATTERNS if f.get(k, 0.0) > 0]
    penalties = [
        k
        for k in ["words_under_8", "has_question", "has_excl", "has_all_caps", "yes_no_q", "front_deictic_bare"]
        if f.get(k, 0.0) > 0
    ]
    return {
        "hook": h,
        "chars": len(h.strip()),
        "words": len(re.findall(r"[a-zA-Z']+", h.strip())),
        "score_approach_1_surface": round(s1, 3),
        "score_approach_2_psycholinguistic": round(s2, 3),
        "score_approach_3_full": round(s3, 3),
        "active_archetypes": active_archetypes,
        "triggered_penalties": penalties,
    }


def main():
    parser = argparse.ArgumentParser(description="Quantitative Hook Scorer & A/B Predictor")
    parser.add_argument("hooks", nargs="+", help="One or two hooks to score/compare")
    parser.add_argument("--compare", action="store_true", help="Compare two hooks head-to-head")
    args = parser.parse_args()
    locked = load_locked_weights()
    results = [diagnose_hook(h, locked) for h in args.hooks]
    if len(results) == 2:
        a, b = results[0], results[1]
        winner = "Hook A" if a["score_approach_3_full"] >= b["score_approach_3_full"] else "Hook B"
        print(json.dumps({"predicted_winner": winner, "hook_a": a, "hook_b": b}, indent=2))
    else:
        print(json.dumps(results[0] if len(results) == 1 else results, indent=2))


if __name__ == "__main__":
    main()

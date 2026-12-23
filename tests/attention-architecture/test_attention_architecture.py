#!/usr/bin/env python3
"""Stdlib tests for the attention-architecture skill."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILL_DIR = ROOT / "skills" / "attention-architecture"
SKILL_MD = SKILL_DIR / "SKILL.md"
TEST_DIR = ROOT / "tests" / "attention-architecture"

PORTABLE_FRONTMATTER_KEYS = {
    "name",
    "description",
    "license",
    "allowed-tools",
    "metadata",
    "compatibility",
}


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Parse flat YAML key-value frontmatter and return (frontmatter, body)."""
    match = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.DOTALL)
    if not match:
        raise AssertionError("SKILL.md must begin with valid --- YAML frontmatter ---")
    raw_fm, body = match.group(1), match.group(2)
    fm: dict[str, str] = {}
    for line in raw_fm.splitlines():
        if not line.strip() or line.strip().startswith("#"):
            continue
        if ":" not in line:
            raise AssertionError(f"Unexpected non-key-value frontmatter line: {line!r}")
        key, val = line.split(":", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
            val = val[1:-1]
        fm[key] = val
    return fm, body


class AttentionArchitectureTests(unittest.TestCase):
    """Validate structure, links, bundled hook scorer, and public-tree hygiene."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.raw = SKILL_MD.read_text(encoding="utf-8")
        cls.fm, cls.body = parse_frontmatter(cls.raw)

    def test_frontmatter_metadata(self) -> None:
        self.assertTrue(set(self.fm.keys()).issubset(PORTABLE_FRONTMATTER_KEYS))
        name = self.fm.get("name", "")
        self.assertEqual(name, "attention-architecture")
        self.assertEqual(name, SKILL_DIR.name)
        self.assertRegex(name, r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertLessEqual(len(name), 64)

    def test_description_triggers_and_limits(self) -> None:
        desc = self.fm.get("description", "")
        self.assertTrue(desc)
        self.assertLessEqual(len(desc), 1024)
        self.assertNotIn("<", desc)
        self.assertNotIn(">", desc)
        self.assertIn("Use when", desc)

    def test_reference_links_resolve(self) -> None:
        refs = sorted(set(re.findall(r"references/[a-z0-9_-]+\.md", self.body)))
        self.assertGreaterEqual(len(refs), 8)
        for rel in refs:
            target = SKILL_DIR / rel
            self.assertTrue(target.is_file(), f"Missing reference file: {rel}")

    def test_hook_scorer_runs_locally(self) -> None:
        scorer = SKILL_DIR / "scripts" / "hook_scorer.py"
        weights = SKILL_DIR / "scripts" / "locked_hook_weights.json"
        self.assertTrue(scorer.is_file())
        self.assertTrue(weights.is_file())
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                str(scorer),
                "--compare",
                "Why 1 Coffee Shop Tried Making It Harder For People To Get Coffee",
                "Who's Really To Blame For The Ridiculous Amounts Of Trash We Produce?",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertIn("predicted_winner", data)
        self.assertIn("hook_a", data)
        self.assertIn("hook_b", data)

    def test_public_tree_hygiene(self) -> None:
        forbidden_patterns = [
            "/" + "Users/",
            "~/" + "workspace",
            "ev" + "als/",
            "held" + "out-1/",
            "held" + "out-2/",
            "runs-" + "g0",
            "runs-" + "g1",
            "runs-" + "g2",
        ]
        for folder in (SKILL_DIR, TEST_DIR):
            for path in folder.rglob("*"):
                if path.is_file() and "__pycache__" not in path.parts:
                    content = path.read_text(encoding="utf-8")
                    for pat in forbidden_patterns:
                        self.assertNotIn(
                            pat,
                            content,
                            f"Forbidden public-tree pattern {pat!r} found in {path}",
                        )


if __name__ == "__main__":
    unittest.main()

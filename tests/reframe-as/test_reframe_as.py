#!/usr/bin/env python3
"""Stdlib tests for the reframe-as skill."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILL_DIR = ROOT / "skills" / "reframe-as"
SKILL_MD = SKILL_DIR / "SKILL.md"
TEST_DIR = ROOT / "tests" / "reframe-as"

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


class ReframeAsTests(unittest.TestCase):
    """Validate structure, mechanisms, and public-tree hygiene of reframe-as."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.raw = SKILL_MD.read_text(encoding="utf-8")
        cls.fm, cls.body = parse_frontmatter(cls.raw)

    def test_frontmatter_metadata(self) -> None:
        self.assertTrue(set(self.fm.keys()).issubset(PORTABLE_FRONTMATTER_KEYS))
        name = self.fm.get("name", "")
        self.assertEqual(name, "reframe-as")
        self.assertEqual(name, SKILL_DIR.name)
        self.assertRegex(name, r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertLessEqual(len(name), 64)

    def test_description_triggers_and_limits(self) -> None:
        desc = self.fm.get("description", "")
        self.assertTrue(desc)
        self.assertLessEqual(len(desc), 1024)
        self.assertNotIn("<", desc)
        self.assertNotIn(">", desc)
        self.assertTrue("Use for" in desc or "Use when" in desc)
        self.assertIn("reframe", desc)
        self.assertIn("lens", desc.lower())

    def test_body_size_and_core_mechanisms(self) -> None:
        lines = self.body.splitlines()
        self.assertLess(len(lines), 500)
        body_lower = self.body.lower()

        # Named lens + default fallback + grounding
        self.assertIn("in the lens they name", body_lower)
        self.assertIn("standard expert lens if none is named", body_lower)
        self.assertIn("files", body_lower)
        self.assertIn("code", body_lower)

        # Disambiguation with falsifier
        self.assertIn("more than one problem", body_lower)
        self.assertIn("falsifier", body_lower)

        # Four numbered steps
        for step in ("1. ", "2. ", "3. ", "4. "):
            self.assertIn(step, self.body)
        self.assertIn("neighboring fields", body_lower)

        # Lens discipline, code-span preservation, conditional anchoring, and anti-fluff
        self.assertIn("prefer checkable nouns over adjectives", body_lower)
        self.assertIn("retire the source-lens words", body_lower)
        self.assertIn("inside paths, filenames and code spans", body_lower)
        self.assertIn("when code or files are present", body_lower)
        self.assertIn("no preamble, no closing offer, no padding", body_lower)

        # Link verification and offline honesty
        self.assertIn("open every link", body_lower)
        self.assertIn("never guess a url", body_lower)

    def test_public_tree_hygiene(self) -> None:
        forbidden_patterns = [
            "/" + "Users/",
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

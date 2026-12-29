"""Tests for the offline setup wizard and multi-agent discovery files."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class WizardTest(unittest.TestCase):
    def test_questions_yaml_is_valid(self):
        data = yaml.safe_load((ROOT / "wizard" / "questions.yaml").read_text(encoding="utf-8"))
        self.assertIsInstance(data, dict)
        self.assertGreaterEqual(len(data["questions"]), 7)
        self.assertEqual(len(data["agreement"]), 4)

    def test_wizard_html_is_offline_and_under_200kb(self):
        html_path = ROOT / "wizard" / "index.html"
        raw = html_path.read_bytes()
        self.assertLess(len(raw), 200 * 1024)
        text = raw.decode("utf-8")
        # No external script/stylesheet/font links.
        self.assertIsNone(re.search(r"<script[^>]+src=['\"]https?://", text, re.I))
        self.assertIsNone(re.search(r"<link[^>]+href=['\"]https?://", text, re.I))
        for item in (
            "I understand this finds leads, not proof.",
            "I will review every packet myself before sharing it with anyone.",
            "I will not automate filing or send bulk tips.",
            "I will keep names of flagged organizations private.",
            "fraudwatch.config.yaml",
            "SETUP.md",
            "PACK_BUILD_PROMPT.md",
        ):
            self.assertIn(item, text)

    def test_multi_agent_pointer_files_exist(self):
        for rel in ("CLAUDE.md", "GEMINI.md", ".github/copilot-instructions.md"):
            p = ROOT / rel
            self.assertTrue(p.is_file(), rel)
            self.assertIn("AGENTS.md", p.read_text(encoding="utf-8"), rel)


if __name__ == "__main__":
    unittest.main()

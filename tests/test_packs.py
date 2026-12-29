"""Tests for the built-in public-API starter packs and local HTML viewer."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "engine"
ACCUSING = re.compile(r"\b(fraud|fraudster|guilty|criminal|scam|illegal)\b", re.I)

STARTER_PACKS = {
    "grants-usaspending": {
        "planted": {"Zorbex Federal Demo LLC", "Kandor Public Demo Inc"},
        "honest": {"Meridian Solo Demo Corp", "Qorix Repeat Demo LLC"},
    },
    "biomed-nih": {
        "planted": {"Helixis Demo Research LLC", "Vantrix Demo BioLabs Inc"},
        "honest": {"Northstar Demo Cancer Center", "Bridle Demo Lab LLC"},
    },
    "nonprofits-990": {
        "planted": {"Trellis Demo Charity Inc", "Corvix Demo Foundation LLC"},
        "honest": {"Harbor Spenddown Demo Trust", "Summit Capital Demo Fund"},
    },
}


class StarterPacksTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="fwpack-"))
        self.addCleanup(shutil.rmtree, self.home, True)

    def fw(self, *args):
        env = dict(os.environ, FW_HOME=str(self.home), PYTHONPATH=str(ENGINE))
        r = subprocess.run(
            [sys.executable, "-m", "fw", *args],
            cwd=self.home,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(r.returncode, 0, f"fw {' '.join(args)} failed:\n{r.stdout}\n{r.stderr}")
        return r

    def test_every_source_has_terms_url(self):
        for pack_name in STARTER_PACKS:
            pdir = ROOT / "packs" / pack_name
            meta = yaml.safe_load((pdir / "pack.yaml").read_text(encoding="utf-8"))
            for src in meta["sources"]:
                sdata = yaml.safe_load((pdir / "sources" / f"{src}.yaml").read_text(encoding="utf-8"))
                self.assertTrue(sdata.get("terms_url", "").startswith("https://"), f"{pack_name}/{src}")

    def test_starter_packs_run_offline_and_flag_only_planted(self):
        for pack_name, expected in STARTER_PACKS.items():
            sub_home = self.home / pack_name
            sub_home.mkdir()
            env = dict(os.environ, FW_HOME=str(sub_home), PYTHONPATH=str(ENGINE))
            r = subprocess.run(
                [sys.executable, "-m", "fw", "run", "--pack", pack_name, "--offline"],
                cwd=sub_home,
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(r.returncode, 0, f"{pack_name}:\n{r.stdout}\n{r.stderr}")
            packets = sorted((sub_home / "packets" / "unreviewed").glob("*.md"))
            self.assertEqual(len(packets), len(expected["planted"]), f"{pack_name}: {[p.name for p in packets]}")
            joined = "\n".join(p.read_text(encoding="utf-8") for p in packets)
            for name in expected["planted"]:
                self.assertIn(name, joined, pack_name)
            for name in expected["honest"]:
                self.assertNotIn(name, joined, pack_name)
            self.assertIsNone(ACCUSING.search(joined), f"{pack_name}: {ACCUSING.search(joined)}")

    def test_review_html_generates_offline_viewer(self):
        self.fw("run", "--pack", "demo", "--offline")
        self.fw("review", "html")
        viewer = self.home / "packets" / "review.html"
        self.assertTrue(viewer.is_file())
        text = viewer.read_text(encoding="utf-8")
        self.assertIn("Zzyx Demo Health LLC", text)
        self.assertNotIn("cdn.", text.lower())


if __name__ == "__main__":
    unittest.main()

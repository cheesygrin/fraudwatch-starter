"""Tests for tools/leakcheck.py and tools/build_blocklist.py.

Secret-shaped test values are assembled at runtime so this file passes leakcheck itself.
"""
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build_blocklist  # noqa: E402
import leakcheck  # noqa: E402

AT = "@"
REAL_EMAIL = "owner" + AT + "acme-holdings.co"
REAL_PHONE = "(813) " + "867-" + "5309"
REAL_EIN = "59" + "-" + "1234567"
TS_HOST = "some-mac-mini.tail1234" + ".ts" + ".net"
GH_TOKEN = "gh" + "p_" + "a" * 36
HOME = "/Us" + "ers/" + "jsmith/projects"
TAIL_IP = "100." + "101.12.7"


def kinds(line):
    return {k for k, _ in leakcheck.pattern_hits(line)}


class Patterns(unittest.TestCase):
    def test_catches_real_shapes(self):
        self.assertIn("email", kinds(f"contact {REAL_EMAIL} today"))
        self.assertIn("phone", kinds(f"call {REAL_PHONE}"))
        self.assertIn("ein", kinds(f"EIN {REAL_EIN}"))
        self.assertIn("internal_host", kinds(f"http://{TS_HOST}:8081"))
        self.assertIn("api_key", kinds(f"token={GH_TOKEN}"))
        self.assertIn("home_path", kinds(f"cd {HOME}"))
        self.assertIn("private_ip", kinds(f"ssh {TAIL_IP}"))
        self.assertIn("private_key", kinds("-----BEGIN RSA " + "PRIVATE KEY-----"))

    def test_safe_fixture_forms_pass(self):
        self.assertEqual(kinds("jane" + AT + "example.com"), set())
        self.assertEqual(kinds("(352) 555-0142"), set())
        self.assertEqual(kinds("EIN 00-1234567"), set())
        self.assertEqual(kinds("/home/" + "you/fraudwatch"), set())

    def test_ordinary_text_passes(self):
        self.assertEqual(kinds("version 3.12 released 2026-01-05, see section 10.2"), set())
        self.assertEqual(kinds("lock = threading.local()"), set())


class BlocklistMatching(unittest.TestCase):
    def setUp(self):
        self.bl = leakcheck.Blocklist(
            ["Qwxz Care Partners, LLC", "1420 Demo Harbor Blvd", "00-1122334", "abc", "# note"]
        )

    def test_ignores_case_and_punctuation(self):
        self.assertTrue(self.bl.find("payee: QWXZ CARE PARTNERS LLC"))
        self.assertTrue(self.bl.find("qwxz-care-partners_llc.json"))
        self.assertTrue(self.bl.find("at 1420 demo harbor blvd."))

    def test_id_with_or_without_dashes(self):
        self.assertTrue(self.bl.find("ein=001122334"))
        self.assertTrue(self.bl.find("EIN 00-1122334"))

    def test_no_partial_word_match(self):
        self.assertFalse(self.bl.find("qwxz care partnership llcs"))

    def test_short_terms_skipped(self):
        self.assertEqual(self.bl.skipped, 1)
        self.assertFalse(self.bl.find("abc"))


class EndToEnd(unittest.TestCase):
    def run_check(self, repo, *args):
        return subprocess.run(
            [sys.executable, str(ROOT / "tools" / "leakcheck.py"), str(repo), *args],
            capture_output=True, text=True,
        )

    def git(self, repo, *args):
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t" + AT + "example.com",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t" + AT + "example.com")
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)

    def test_clean_repo_passes_and_dirty_fails(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            repo, bl = d / "repo", d / "blocklist.txt"
            repo.mkdir()
            bl.write_text("Qwxz Care Partners LLC\n")
            (repo / "ok.md").write_text("Zzyx Demo Health LLC, 12 Example St\n")
            self.git(repo, "init", "-q")
            r = self.run_check(repo, "--blocklist", str(bl))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

            (repo / "notes.md").write_text("lead: qwxz care partners, llc\n")
            r = self.run_check(repo, "--blocklist", str(bl))
            self.assertEqual(r.returncode, 1)
            self.assertIn("notes.md:1", r.stdout)
            self.assertNotIn("qwxz", r.stdout.lower())  # redacted by default

    def test_deleted_file_still_caught_in_history(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            repo, bl = d / "repo", d / "blocklist.txt"
            repo.mkdir()
            bl.write_text("Qwxz Care Partners LLC\n")
            self.git(repo, "init", "-q")
            (repo / "leads.txt").write_text("Qwxz Care Partners LLC\n")
            self.git(repo, "add", "-A")
            self.git(repo, "commit", "-qm", "add")
            self.git(repo, "rm", "-q", "leads.txt")
            (repo / "ok.md").write_text("clean\n")
            self.git(repo, "add", "-A")
            self.git(repo, "commit", "-qm", "remove")
            self.assertEqual(self.run_check(repo, "--blocklist", str(bl)).returncode, 0)
            r = self.run_check(repo, "--blocklist", str(bl), "--history")
            self.assertEqual(r.returncode, 1)
            self.assertIn("history@", r.stdout)

    def test_blocklist_inside_repo_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            (repo / "blocklist.txt").write_text("Qwxz Care Partners LLC\n")
            r = self.run_check(repo, "--blocklist", str(repo / "blocklist.txt"))
            self.assertEqual(r.returncode, 2)

    def test_binary_files_fail_unless_allowed(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            (repo / "scan.pdf").write_bytes(b"%PDF-1.7\0\0")
            self.assertEqual(self.run_check(repo, "--patterns-only").returncode, 1)
            (repo / ".leakcheck-allow").write_text("path:scan.pdf\n")
            self.assertEqual(self.run_check(repo, "--patterns-only").returncode, 0)


class BuildBlocklist(unittest.TestCase):
    def test_collects_from_sqlite_csv_and_notes(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            con = sqlite3.connect(d / "leads.db")
            con.execute("CREATE TABLE lead (name TEXT, addr TEXT, ein TEXT, status TEXT)")
            con.execute("INSERT INTO lead VALUES (?,?,?,?)",
                        ("Qwxz Care Partners LLC", "1420 Demo Harbor Blvd", "00-1122334", "open"))
            con.commit()
            con.close()
            (d / "x.csv").write_text("name,city\nVexmoor Demo Mobility Inc,Tampa\n")
            (d / "draft.md").write_text("We looked at Quorvale Home Health of Demo County and its owner.\n")
            out = d / "bl.txt"
            build_blocklist.main([str(d / "leads.db"), str(d / "x.csv"), str(d / "draft.md"), "--out", str(out)])
            text = out.read_text()
            for want in ("Qwxz Care Partners LLC", "1420 Demo Harbor Blvd", "00-1122334",
                         "Vexmoor Demo Mobility Inc", "Quorvale Home Health of Demo County"):
                self.assertIn(want, text)
            self.assertNotIn("open\n", text)   # generic single word left out
            self.assertNotIn("Tampa\n", text)


if __name__ == "__main__":
    unittest.main()

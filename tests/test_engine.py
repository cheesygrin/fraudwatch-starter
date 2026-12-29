"""Outside-in tests for the engine. They follow docs/ENGINE_SPEC.md.

These tests are the acceptance gate for engine work. Do not edit them to make a
build pass. If one is wrong, say so in your report and leave it failing.
"""
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "engine"
BUILT = (ENGINE / "fw" / "cli.py").exists()

PLANTED = ["Zzyx Demo Health LLC", "Qwxz Demo Supply Inc", "Vexmoor Demo Services LLC"]
HONEST = ["Quorvale Demo Holdings LLC", "Brelt Demo Logistics Inc"]
OFFICE = "100 example st ste 200"
ACCUSING = re.compile(r"\b(fraud|fraudster|guilty|criminal|scam|illegal)\b", re.I)


class EngineCase(unittest.TestCase):
    def setUp(self):
        if not BUILT:
            self.skipTest("engine not built yet")
        self.home = Path(tempfile.mkdtemp(prefix="fwtest-"))
        self.addCleanup(shutil.rmtree, self.home, True)
        self.packs_dir = None

    def fw(self, *args, check=True):
        env = dict(os.environ, FW_HOME=str(self.home), PYTHONPATH=str(ENGINE))
        if self.packs_dir:
            env["FW_PACKS_DIR"] = str(self.packs_dir)
        r = subprocess.run([sys.executable, "-m", "fw", *args], cwd=self.home, env=env,
                           capture_output=True, text=True, timeout=300)
        if check:
            self.assertEqual(r.returncode, 0, f"fw {' '.join(args)} failed:\n{r.stdout}\n{r.stderr}")
        return r

    def db(self):
        con = sqlite3.connect(self.home / "data" / "fraudwatch.db")
        self.addCleanup(con.close)
        return con

    def packets(self, sub="unreviewed"):
        return sorted((self.home / "packets" / sub).glob("*.md"))


class Core(EngineCase):
    """ingest + resolve"""

    def setUp(self):
        super().setUp()
        self.fw("ingest", "--pack", "demo", "--offline")
        self.fw("resolve", "--pack", "demo")
        self.con = self.db()

    def one(self, sql, *args):
        return self.con.execute(sql, args).fetchone()[0]

    def test_raw_tables_loaded_and_logged(self):
        self.assertGreater(self.one("SELECT count(*) FROM raw_awards"), 30)
        self.assertGreater(self.one("SELECT count(*) FROM raw_registry"), 30)
        self.assertEqual(self.one("SELECT count(DISTINCT table_name) FROM source_run"), 2)

    def test_entity_count_in_range(self):
        n = self.one("SELECT count(*) FROM entity")
        self.assertTrue(35 <= n <= 60, n)

    def test_named_organizations_exist_once(self):
        for name in PLANTED + HONEST:
            self.assertEqual(self.one("SELECT count(*) FROM entity WHERE name = ?", name), 1, name)

    def test_spelling_variant_merges_across_sources(self):
        eid = self.one("SELECT entity_id FROM entity WHERE name = ?", PLANTED[0])
        tables = {r[0] for r in self.con.execute(
            "SELECT DISTINCT source_table FROM entity_link WHERE entity_id = ?", (eid,))}
        self.assertEqual(tables, {"raw_awards", "raw_registry"})
        self.assertGreaterEqual(self.one(
            "SELECT count(*) FROM raw_awards WHERE entity_id = ? AND recipient_name LIKE 'ZZYX DEMO HEALTH%'", eid), 1)

    def test_shared_address_does_not_merge(self):
        n = self.one("SELECT count(*) FROM entity WHERE address_norm = ?", OFFICE)
        self.assertGreaterEqual(n, 6)

    def test_every_row_linked_once(self):
        for t in ("raw_awards", "raw_registry"):
            self.assertEqual(self.one(f"SELECT count(*) FROM {t} WHERE entity_id IS NULL"), 0, t)

    def test_running_twice_changes_nothing(self):
        before = (self.one("SELECT count(*) FROM entity"), self.one("SELECT count(*) FROM raw_awards"),
                  self.one("SELECT count(*) FROM entity_link"))
        self.fw("ingest", "--pack", "demo", "--offline")
        self.fw("resolve", "--pack", "demo")
        after = (self.one("SELECT count(*) FROM entity"), self.one("SELECT count(*) FROM raw_awards"),
                 self.one("SELECT count(*) FROM entity_link"))
        self.assertEqual(before, after)


class Screens(EngineCase):
    """screen stage + lead table"""

    def setUp(self):
        super().setUp()
        for stage in ("ingest", "resolve", "screen"):
            self.fw(stage, "--pack", "demo", *(["--offline"] if stage == "ingest" else []))
        self.con = self.db()

    def screens_for(self, name):
        return {r[0] for r in self.con.execute(
            "SELECT DISTINCT f.screen FROM flag f JOIN entity e USING (entity_id) WHERE e.name = ?", (name,))}

    def test_planted_cases_trip_two_or_more_screens(self):
        for name in PLANTED:
            self.assertGreaterEqual(len(self.screens_for(name)), 2, name)

    def test_honest_outliers_trip_exactly_one(self):
        self.assertEqual(self.screens_for("Quorvale Demo Holdings LLC"), {"formed_before_award"})
        self.assertEqual(self.screens_for("Brelt Demo Logistics Inc"), {"amount_outlier"})

    def test_office_building_is_flagged_but_not_a_lead(self):
        rows = self.con.execute(
            "SELECT e.entity_id, count(DISTINCT f.screen) FROM entity e JOIN flag f USING (entity_id) "
            "WHERE e.address_norm = ? GROUP BY e.entity_id", (OFFICE,)).fetchall()
        self.assertGreaterEqual(len(rows), 6)
        self.assertTrue(all(n == 1 for _, n in rows), rows)

    def test_leads_are_exactly_the_planted_cases(self):
        names = {r[0] for r in self.con.execute(
            "SELECT e.name FROM lead l JOIN entity e USING (entity_id)")}
        self.assertEqual(names, set(PLANTED))
        self.assertEqual({r[0] for r in self.con.execute("SELECT DISTINCT status FROM lead")}, {"queued"})

    def test_every_flag_carries_its_plain_words(self):
        bad = self.con.execute(
            "SELECT count(*) FROM flag WHERE says IS NULL OR says = '' OR innocent IS NULL OR innocent = '' "
            "OR evidence_table IS NULL OR evidence_key IS NULL").fetchone()[0]
        self.assertEqual(bad, 0)

    def test_all_four_screens_fire(self):
        got = {r[0] for r in self.con.execute("SELECT DISTINCT screen FROM flag")}
        self.assertEqual(got, {"formed_before_award", "paid_after_dissolved", "address_cluster", "amount_outlier"})

    def test_running_twice_does_not_duplicate_flags(self):
        n = self.con.execute("SELECT count(*) FROM flag").fetchone()[0]
        self.fw("screen", "--pack", "demo")
        self.assertEqual(self.db().execute("SELECT count(*) FROM flag").fetchone()[0], n)


class Guards(EngineCase):
    """things the engine must refuse"""

    def copy_demo(self):
        self.packs_dir = self.home / "packs"
        shutil.copytree(ROOT / "packs" / "demo", self.packs_dir / "demo")
        return self.packs_dir / "demo"

    def add_screen(self, pack, name, text):
        import yaml
        (pack / "screens" / f"{name}.sql").write_text(text)
        meta = yaml.safe_load((pack / "pack.yaml").read_text())
        meta["screens"] = list(meta["screens"]) + [name]
        (pack / "pack.yaml").write_text(yaml.safe_dump(meta))

    def run_to_screen(self):
        self.fw("ingest", "--pack", "demo", "--offline")
        self.fw("resolve", "--pack", "demo")
        return self.fw("screen", "--pack", "demo", check=False)

    def test_screen_reading_a_forbidden_input_is_refused(self):
        pack = self.copy_demo()
        self.add_screen(pack, "bad_profile",
                        "-- screen: bad_profile\n-- severity: 1\n-- says: x\n-- innocent: y\n"
                        "SELECT entity_id, 'entity' AS evidence_table, entity_id AS evidence_key, 1 AS value "
                        "FROM entity WHERE nationality = 'x';\n")
        r = self.run_to_screen()
        self.assertEqual(r.returncode, 1)
        self.assertIn("bad_profile", r.stdout + r.stderr)

    def test_screen_without_innocent_line_is_refused(self):
        pack = self.copy_demo()
        self.add_screen(pack, "no_innocent",
                        "-- screen: no_innocent\n-- severity: 1\n-- says: x\n"
                        "SELECT entity_id, 'entity' AS evidence_table, entity_id AS evidence_key, 1 AS value "
                        "FROM entity LIMIT 1;\n")
        r = self.run_to_screen()
        self.assertEqual(r.returncode, 1)
        self.assertIn("no_innocent", r.stdout + r.stderr)

    def test_engine_has_no_way_to_send_anything(self):
        banned = re.compile(r"^\s*(?:import|from)\s+(smtplib|selenium|playwright|webbrowser|pyautogui)\b", re.M)
        for py in ENGINE.rglob("*.py"):
            self.assertIsNone(banned.search(py.read_text(encoding="utf-8")), py)

    def test_offline_run_makes_no_network_connection(self):
        guard = self.home / "sitecustomize.py"
        guard.write_text(
            "import socket\n"
            "def _no(*a, **k):\n    raise OSError('network used during --offline')\n"
            "socket.socket.connect = _no\nsocket.create_connection = _no\n")
        env = dict(os.environ, FW_HOME=str(self.home), PYTHONPATH=f"{self.home}{os.pathsep}{ENGINE}")
        r = subprocess.run([sys.executable, "-m", "fw", "run", "--pack", "demo", "--offline"],
                           cwd=self.home, env=env, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class Run(EngineCase):
    """challenge stub + packets + review + cap"""

    def test_full_offline_run_writes_exactly_the_planted_packets(self):
        self.fw("run", "--pack", "demo", "--offline")
        files = self.packets()
        self.assertEqual(len(files), 3, [f.name for f in files])
        text = "\n".join(f.read_text(encoding="utf-8") for f in files)
        for name in PLANTED:
            self.assertIn(name, text)
        for name in HONEST:
            self.assertNotIn(name, text)

    def test_packet_has_every_required_part_and_no_accusations(self):
        self.fw("run", "--pack", "demo", "--offline")
        checklist = [ln for ln in (ROOT / "docs" / "GROUND_RULES.md").read_text().splitlines()
                     if ln.startswith("- [ ]")]
        self.assertEqual(len(checklist), 7)
        for f in self.packets():
            body = f.read_text(encoding="utf-8")
            for heading in ("What the records show", "Innocent explanations considered",
                            "What is not known", "What would settle it"):
                self.assertIn(heading, body, f.name)
            for line in checklist:
                self.assertIn(line, body, f.name)
            self.assertIn("not a finding of wrongdoing", body, f.name)
            self.assertIsNone(ACCUSING.search(body), f"{f.name}: {ACCUSING.search(body)}")
            self.assertRegex(body, r"raw_(awards|registry)")

    def test_weekly_cap_holds_the_rest_for_later(self):
        self.fw("run", "--pack", "demo", "--offline", "--weekly-cap", "1")
        self.assertEqual(len(self.packets()), 1)
        con = self.db()
        self.assertEqual(con.execute("SELECT count(*) FROM lead WHERE status = 'survived'").fetchone()[0], 2)
        self.assertEqual(con.execute("SELECT count(*) FROM lead WHERE status = 'packeted'").fetchone()[0], 1)

    def test_running_twice_makes_no_extra_packets(self):
        self.fw("run", "--pack", "demo", "--offline")
        self.fw("run", "--pack", "demo", "--offline")
        self.assertEqual(len(self.packets()), 3)
        self.assertEqual(self.db().execute("SELECT count(*) FROM packet").fetchone()[0], 3)

    def test_review_keep_and_dismiss_move_files_and_nothing_else(self):
        self.fw("run", "--pack", "demo", "--offline")
        ids = [r[0] for r in self.db().execute("SELECT packet_id FROM packet ORDER BY packet_id")]
        listing = self.fw("review", "list").stdout
        for name in PLANTED:
            self.assertIn(name, listing)
        self.fw("review", "keep", str(ids[0]))
        self.fw("review", "dismiss", str(ids[1]))
        self.assertEqual((len(self.packets()), len(self.packets("reviewed")), len(self.packets("dismissed"))),
                         (1, 1, 1))
        got = {r[0] for r in self.db().execute("SELECT status FROM lead")}
        self.assertEqual(got, {"reviewed", "dismissed", "packeted"})

    def test_status_command_reports_counts(self):
        self.fw("run", "--pack", "demo", "--offline")
        out = self.fw("status").stdout
        self.assertIn("3", out)


class Doctor(EngineCase):
    """hardware check + tuning"""

    def test_doctor_json_reports_the_machine(self):
        info = json.loads(self.fw("doctor", "--json").stdout)
        for key in ("os", "cpu_cores", "ram_gb", "gpus", "disk_free_gb", "endpoints", "size_class"):
            self.assertIn(key, info)
        self.assertGreaterEqual(info["cpu_cores"], 1)
        self.assertGreater(info["ram_gb"], 0)
        self.assertIsInstance(info["gpus"], list)
        self.assertTrue((self.home / "data" / "hardware.json").exists())

    def test_doctor_plain_output_is_readable(self):
        out = self.fw("doctor").stdout
        self.assertNotIn("{", out)
        self.assertRegex(out.lower(), r"memory|ram")

    def test_tune_offline_picks_measured_settings(self):
        out = self.fw("tune", "--offline").stdout
        self.assertGreater(len(out.strip()), 40)
        tuning = json.loads((self.home / "data" / "tuning.json").read_text())
        ep = tuning["endpoints"][0]
        self.assertIn(ep["parallel"], (1, 2, 4, 8))
        self.assertGreaterEqual(ep["timeout_s"], 60)
        self.assertGreater(ep["tokens_per_s"], 0)
        self.assertIn("measured_at", ep)

    def test_challenge_survives_a_dead_endpoint(self):
        (self.home / "fraudwatch.config.yaml").write_text(
            "pack: demo\nendpoints:\n  - name: dead\n    base_url: http://127.0.0.1:9/v1\n    model: none\n")
        for stage in ("ingest", "resolve", "screen"):
            self.fw(stage, "--pack", "demo", *(["--offline"] if stage == "ingest" else []))
        r = self.fw("challenge", "--pack", "demo", check=False)
        self.assertIn(r.returncode, (0, 1))
        self.assertNotIn("Traceback", r.stderr)
        con = self.db()
        self.assertEqual(con.execute("SELECT count(*) FROM lead WHERE status = 'queued'").fetchone()[0], 3)


if __name__ == "__main__":
    unittest.main()

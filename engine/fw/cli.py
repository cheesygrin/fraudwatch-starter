"""Command-line entry point for the `fw` engine."""

from __future__ import annotations

import argparse
import json
import sys

from .challenge import run_challenge
from .config import get_home, get_packs_dir, load_config
from .db import open_db
from .doctor import format_doctor_plain, run_doctor
from .ingest import run_ingest
from .packet import run_packet
from .packs import PackError, list_packs, load_pack
from .resolve import run_resolve
from .review import build_html_viewer, dismiss_packet, keep_packet, list_unreviewed
from .screen import run_screen
from .tune import run_tune


def _print_err(msg: str) -> None:
    print(msg, file=sys.stderr)


def _load_ctx(pack_arg: str | None):
    home = get_home()
    cfg = load_config(home)
    pack_name = pack_arg or cfg.get("pack") or "demo"
    pack = load_pack(pack_name, get_packs_dir())
    return home, cfg, pack


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fw", description="Public-records anomaly engine (leads, not verdicts).")
    sub = p.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("ingest", help="Load source data into the local SQLite database.")
    sp.add_argument("--pack", help="Pack name (default: config pack or demo).")
    sp.add_argument("--offline", action="store_true", help="Read bundled synthetic fixtures; no network.")

    sp = sub.add_parser("resolve", help="Link records belonging to the same organization.")
    sp.add_argument("--pack", help="Pack name.")

    sp = sub.add_parser("screen", help="Run deterministic SQL screens and build leads.")
    sp.add_argument("--pack", help="Pack name.")

    sp = sub.add_parser("challenge", help="Ask the model to try to explain each lead innocently.")
    sp.add_argument("--pack", help="Pack name.")
    sp.add_argument("--offline", action="store_true", help="Use the built-in offline stub; no network.")

    sp = sub.add_parser("packet", help="Write review packets for surviving leads.")
    sp.add_argument("--pack", help="Pack name.")
    sp.add_argument("--weekly-cap", type=int, help="Override weekly packet cap.")

    sp = sub.add_parser("run", help="Run ingest, resolve, screen, challenge, and packet in order.")
    sp.add_argument("--pack", help="Pack name.")
    sp.add_argument("--offline", action="store_true", help="Offline mode using fixtures and stub.")
    sp.add_argument("--weekly-cap", type=int, help="Override weekly packet cap.")

    sp = sub.add_parser("review", help="Review generated packets locally (never sends anything).")
    rsub = sp.add_subparsers(dest="review_action", required=True)
    rsub.add_parser("list", help="List unreviewed packets.")
    rk = rsub.add_parser("keep", help="Mark a packet reviewed.")
    rk.add_argument("id", type=int, help="Packet ID.")
    rd = rsub.add_parser("dismiss", help="Dismiss a packet.")
    rd.add_argument("id", type=int, help="Packet ID.")
    rsub.add_parser("html", help="Write a local offline HTML review viewer at packets/review.html.")

    sub.add_parser("status", help="Show local database counts.")

    sp = sub.add_parser("doctor", help="Detect hardware and check configured model endpoints.")
    sp.add_argument("--json", action="store_true", help="Print JSON only.")
    sp.add_argument("--discover", action="store_true", help="Probe common localhost ports for local model servers.")

    sp = sub.add_parser("tune", help="Measure endpoint concurrency and pick safe speed settings.")
    sp.add_argument("--offline", action="store_true", help="Run against a built-in simulated endpoint.")

    sub.add_parser("packs", help="List installed packs.")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
        return code

    try:
        cmd = args.command

        if cmd == "packs":
            packs = list_packs(get_packs_dir())
            if not packs:
                print("No packs found.")
                return 0
            for pk in packs:
                print(f"{pk['name']} ({pk['version']}) - {pk['n_sources']} source(s), {pk['n_screens']} screen(s): {pk['summary']}")
            return 0

        if cmd == "doctor":
            home = get_home()
            info = run_doctor(home, discover=bool(args.discover))
            if args.json:
                print(json.dumps(info, indent=2))
            else:
                print(format_doctor_plain(info))
            return 0

        if cmd == "tune":
            home = get_home()
            _, summary = run_tune(home, offline=bool(args.offline))
            print(summary)
            return 0

        if cmd == "status":
            home = get_home()
            con = open_db(home)
            try:
                entities = con.execute("SELECT count(*) FROM entity").fetchone()[0]
                flags = con.execute("SELECT count(*) FROM flag").fetchone()[0]
                leads = con.execute("SELECT status, count(*) AS c FROM lead GROUP BY status").fetchall()
                packets = con.execute("SELECT count(*) FROM packet").fetchone()[0]
            finally:
                con.close()
            lead_map = {r["status"]: r["c"] for r in leads}
            lead_total = sum(lead_map.values())
            print(f"Entities: {entities}")
            print(f"Flags:    {flags}")
            print(f"Leads:    {lead_total} ({', '.join(f'{k}: {v}' for k, v in sorted(lead_map.items())) or 'none'})")
            print(f"Packets:  {packets}")
            return 0

        if cmd == "review":
            home = get_home()
            if args.review_action == "list":
                rows = list_unreviewed(home)
                if not rows:
                    print("No unreviewed packets waiting.")
                    return 0
                for r in rows:
                    print(f"{r['packet_id']}\t{r['name']}\t{r['path']}")
                return 0
            if args.review_action == "keep":
                print(keep_packet(home, args.id))
                return 0
            if args.review_action == "dismiss":
                print(dismiss_packet(home, args.id))
                return 0
            if args.review_action == "html":
                out = build_html_viewer(home)
                print(f"Wrote local packet viewer to {out}. Open it directly in your browser.")
                return 0
            return 2

        home, cfg, pack = _load_ctx(getattr(args, "pack", None))

        if cmd == "ingest":
            counts = run_ingest(home, pack, cfg.get("geography") or {}, offline=bool(args.offline))
            summary = ", ".join(f"{t}: {n} rows" for t, n in counts.items())
            print(f"Ingested {pack['name']} ({summary}).")
            return 0

        if cmd == "resolve":
            n = run_resolve(home, pack)
            print(f"Resolved {n} organizations.")
            return 0

        if cmd == "screen":
            n_flags, n_leads = run_screen(home, pack)
            print(f"Screened {pack['name']}: {n_flags} flag(s), {n_leads} lead(s).")
            return 0

        if cmd == "challenge":
            survived, explained, err = run_challenge(home, pack, offline=bool(args.offline))
            if err:
                _print_err(err)
                return 1
            print(f"Challenged leads: {survived} survived, {explained} explained.")
            return 0

        if cmd == "packet":
            created, held = run_packet(home, weekly_cap=args.weekly_cap)
            msg = f"Wrote {created} packet(s) to packets/unreviewed/."
            if held:
                msg += f" Held {held} surviving lead(s) for a later week due to weekly cap."
            print(msg)
            return 0

        if cmd == "run":
            offline = bool(args.offline)
            counts = run_ingest(home, pack, cfg.get("geography") or {}, offline=offline)
            n_ent = run_resolve(home, pack)
            n_flags, n_leads = run_screen(home, pack)
            survived, explained, err = run_challenge(home, pack, offline=offline)
            if err:
                _print_err(err)
                return 1
            created, held = run_packet(home, weekly_cap=args.weekly_cap)
            total_rows = sum(counts.values())
            print(
                f"Done ({pack['name']}): {total_rows} rows, {n_ent} organizations, {n_flags} flags, "
                f"{n_leads} leads ({survived} survived, {explained} explained), {created} packet(s) written"
                + (f", {held} held by weekly cap." if held else ".")
            )
            return 0

        _print_err(f"Unknown command: {cmd}")
        return 2
    except (PackError, ValueError, RuntimeError) as exc:
        _print_err(str(exc))
        return 1
    except Exception as exc:
        _print_err(f"Unexpected error: {exc}")
        return 1

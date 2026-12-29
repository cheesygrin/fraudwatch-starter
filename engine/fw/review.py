"""Review stage: list, keep, dismiss, or render a local HTML view of packets."""

from __future__ import annotations

import shutil
from pathlib import Path

from .db import ensure_dirs, open_db, utc_now
from .packet import render_review_html


def list_unreviewed(home: Path) -> list[dict[str, object]]:
    con = open_db(home)
    try:
        rows = con.execute(
            "SELECT p.packet_id, e.name, p.path, l.n_screens, l.max_severity "
            "FROM packet p JOIN entity e USING (entity_id) JOIN lead l USING (entity_id) "
            "WHERE l.status = 'packeted' "
            "ORDER BY p.packet_id ASC"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()


def _move_packet(home: Path, packet_id: int, target_sub: str, new_status: str) -> str:
    ensure_dirs(home)
    con = open_db(home)
    try:
        row = con.execute(
            "SELECT p.packet_id, p.entity_id, p.path, e.name "
            "FROM packet p JOIN entity e USING (entity_id) WHERE p.packet_id = ?",
            (packet_id,),
        ).fetchone()
        if row is None:
            raise RuntimeError(f"Packet ID {packet_id} was not found. Run `fw review list` to see available IDs.")
        src = home / str(row["path"])
        dest = home / "packets" / target_sub / src.name
        if src.is_file() and src.resolve() != dest.resolve():
            shutil.move(str(src), str(dest))
        rel = str(dest.relative_to(home))
        now = utc_now()
        con.execute("UPDATE packet SET path = ? WHERE packet_id = ?", (rel, packet_id))
        con.execute("UPDATE lead SET status = ?, updated_at = ? WHERE entity_id = ?", (new_status, now, int(row["entity_id"])))
        con.commit()
        return f"Moved packet #{packet_id} ({row['name']}) to {rel} ({new_status}). Nothing was sent anywhere."
    finally:
        con.close()


def keep_packet(home: Path, packet_id: int) -> str:
    return _move_packet(home, packet_id, "reviewed", "reviewed")


def dismiss_packet(home: Path, packet_id: int) -> str:
    return _move_packet(home, packet_id, "dismissed", "dismissed")


def build_html_viewer(home: Path) -> Path:
    return render_review_html(home)

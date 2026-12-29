"""Screen stage: run deterministic SQL checks and build the lead table."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .db import open_db, utc_now
from .packs import PackError, validate_screen


def _format_says(template: str, params: dict[str, Any], value: Any) -> str:
    ctx = dict(params)
    if value is not None:
        ctx.setdefault("value", value)
        try:
            ctx.setdefault("value_rounded", round(float(value), 2))
        except (TypeError, ValueError):
            pass
    out = template
    for k, v in ctx.items():
        token = "{" + str(k) + "}"
        if token in out:
            out = out.replace(token, str(v))
    return out


def run_screen(home: Path, pack: dict[str, Any]) -> tuple[int, int]:
    forbidden = list(pack.get("forbidden_inputs") or [])
    min_flags = int(pack.get("settings", {}).get("min_flags", 2))

    # Validate every screen before writing anything so refusals leave no partial state.
    for scr in pack["screens"]:
        err = validate_screen(scr, forbidden)
        if err:
            raise PackError(err)

    con = open_db(home)
    now = utc_now()
    try:
        # Clear and recompute flags for deterministic re-runs.
        con.execute("DELETE FROM flag")
        flag_rows = []
        for scr in pack["screens"]:
            bind_params = dict(pack.get("settings") or {})
            bind_params.update(scr.get("params") or {})
            try:
                rows = con.execute(scr["sql"], bind_params).fetchall()
            except Exception as exc:
                raise PackError(f"Screen '{scr['screen']}' failed to run: {exc}")

            for r in rows:
                entity_id = r["entity_id"]
                evidence_table = str(r["evidence_table"])
                evidence_key = str(r["evidence_key"])
                raw_val = r["value"]
                try:
                    value = float(raw_val) if raw_val is not None else 0.0
                except (TypeError, ValueError):
                    value = 0.0
                says = _format_says(scr["says"], bind_params, value)
                flag_rows.append(
                    (
                        int(entity_id),
                        scr["screen"],
                        int(scr["severity"]),
                        value,
                        evidence_table,
                        evidence_key,
                        says,
                        scr["innocent"],
                    )
                )

        if flag_rows:
            con.executemany(
                "INSERT OR IGNORE INTO flag "
                "(entity_id, screen, severity, value, evidence_table, evidence_key, says, innocent) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                flag_rows,
            )

        total_flags = con.execute("SELECT count(*) FROM flag").fetchone()[0]

        agg = con.execute(
            "SELECT entity_id, COUNT(DISTINCT screen) AS n_screens, MAX(severity) AS max_severity "
            "FROM flag GROUP BY entity_id"
        ).fetchall()

        qualifying: set[int] = set()
        for r in agg:
            eid = int(r["entity_id"])
            n_scr = int(r["n_screens"])
            max_sev = int(r["max_severity"])
            if n_scr >= min_flags:
                qualifying.add(eid)
                existing = con.execute("SELECT status FROM lead WHERE entity_id = ?", (eid,)).fetchone()
                if existing is None:
                    con.execute(
                        "INSERT INTO lead (entity_id, n_screens, max_severity, status, challenge_json, updated_at) "
                        "VALUES (?, ?, ?, 'queued', NULL, ?)",
                        (eid, n_scr, max_sev, now),
                    )
                else:
                    con.execute(
                        "UPDATE lead SET n_screens = ?, max_severity = ?, updated_at = ? WHERE entity_id = ?",
                        (n_scr, max_sev, now, eid),
                    )

        # Remove queued leads that no longer meet min_flags.
        if qualifying:
            placeholders = ",".join(["?"] * len(qualifying))
            con.execute(
                f"DELETE FROM lead WHERE status = 'queued' AND entity_id NOT IN ({placeholders})",
                tuple(qualifying),
            )
        else:
            con.execute("DELETE FROM lead WHERE status = 'queued'")

        total_leads = con.execute("SELECT count(*) FROM lead").fetchone()[0]
        con.commit()
        return total_flags, total_leads
    finally:
        con.close()

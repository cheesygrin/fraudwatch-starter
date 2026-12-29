"""Resolve stage: link records belonging to the same organization across sources."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .db import open_db, table_exists

LEGAL_SUFFIXES = (
    "l l c",
    "llc",
    "incorporated",
    "inc",
    "corporation",
    "corp",
    "company",
    "co",
    "pllc",
    "llp",
    "ltd",
    "lp",
    "pc",
    "pa",
)

ADDRESS_ABBR = {
    "street": "st",
    "avenue": "ave",
    "suite": "ste",
    "boulevard": "blvd",
    "road": "rd",
    "drive": "dr",
    "lane": "ln",
    "court": "ct",
    "parkway": "pkwy",
    "highway": "hwy",
}


def normalize_name(name: str | None) -> str:
    if not name:
        return ""
    s = re.sub(r"[^a-z0-9]+", " ", str(name).lower()).strip()
    if not s:
        return ""
    changed = True
    while changed and s:
        changed = False
        for suf in LEGAL_SUFFIXES:
            if s == suf:
                break
            if s.endswith(" " + suf):
                s = s[: -(len(suf) + 1)].strip()
                changed = True
                break
    return s


def normalize_address(address: str | None) -> str:
    if not address:
        return ""
    s = re.sub(r"[^a-z0-9]+", " ", str(address).lower()).strip()
    if not s:
        return ""
    tokens = [ADDRESS_ABBR.get(tok, tok) for tok in s.split()]
    return " ".join(tokens)


def _normalize_id(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"[^a-z0-9]+", "", str(val).lower())


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.parent[rb] = ra
            else:
                self.parent[ra] = rb


def _pick_display_name(names: list[str]) -> str:
    """Prefer mixed-case spellings over ALL-CAPS, then longest, then alphabetical."""
    cleaned = [n.strip() for n in names if n and n.strip()]
    if not cleaned:
        return "Unknown Organization"
    return sorted(
        cleaned,
        key=lambda s: (1 if s.isupper() else 0, -len(s), s.lower()),
    )[0]


def run_resolve(home: Path, pack: dict[str, Any]) -> int:
    con = open_db(home)
    try:
        records: list[dict[str, Any]] = []
        tables_seen: list[str] = []

        for source in pack["sources"]:
            resolve_cfg = source.get("resolve")
            if not isinstance(resolve_cfg, dict):
                continue
            table = str(source["table"])
            if not table_exists(con, table):
                continue
            tables_seen.append(table)
            name_col = resolve_cfg.get("entity_name")
            addr_col = resolve_cfg.get("address")
            id_map = resolve_cfg.get("ids") if isinstance(resolve_cfg.get("ids"), dict) else {}

            select_cols = ["_row_id"]
            if name_col:
                select_cols.append(str(name_col))
            if addr_col:
                select_cols.append(str(addr_col))
            for col in id_map.values():
                if str(col) not in select_cols:
                    select_cols.append(str(col))

            rows = con.execute(f"SELECT {', '.join(select_cols)} FROM {table} ORDER BY _row_id").fetchall()
            for r in rows:
                raw_name = str(r[name_col] or "").strip() if name_col else ""
                raw_addr = str(r[addr_col] or "").strip() if addr_col else ""
                ids = {}
                for id_key, col in id_map.items():
                    nv = _normalize_id(r[str(col)])
                    if nv:
                        ids[str(id_key)] = nv
                records.append(
                    {
                        "table": table,
                        "row_id": int(r["_row_id"]),
                        "name": raw_name,
                        "name_norm": normalize_name(raw_name),
                        "address_norm": normalize_address(raw_addr),
                        "ids": ids,
                    }
                )

        uf = _UnionFind(len(records))
        methods = ["single"] * len(records)

        # Pass 1: shared explicit IDs from resolve.ids
        id_owners: dict[tuple[str, str], int] = {}
        for idx, rec in enumerate(records):
            for id_key, id_val in rec["ids"].items():
                key = (id_key, id_val)
                if key in id_owners:
                    uf.union(id_owners[key], idx)
                    methods[idx] = f"id:{id_key}"
                else:
                    id_owners[key] = idx

        # Pass 2: BOTH name_norm AND address_norm must match (never one alone)
        na_owners: dict[tuple[str, str], int] = {}
        for idx, rec in enumerate(records):
            if rec["name_norm"] and rec["address_norm"]:
                key = (rec["name_norm"], rec["address_norm"])
                if key in na_owners:
                    uf.union(na_owners[key], idx)
                    if methods[idx] == "single":
                        methods[idx] = "name+address"
                else:
                    na_owners[key] = idx

        # Group deterministically by root order
        groups: dict[int, list[int]] = {}
        for idx in range(len(records)):
            root = uf.find(idx)
            groups.setdefault(root, []).append(idx)

        # Sort groups stably so entity_ids don't shift on re-runs
        ordered_groups = sorted(
            groups.values(),
            key=lambda idxs: (
                min((records[i]["name_norm"] or "zzz", records[i]["address_norm"] or "zzz") for i in idxs),
                idxs[0],
            ),
        )

        # Clear and rebuild entity + entity_link + entity_id pointers
        con.execute("DELETE FROM entity_link")
        con.execute("DELETE FROM entity")
        for t in tables_seen:
            con.execute(f"UPDATE {t} SET entity_id = NULL")

        link_batch = []
        table_updates: dict[str, list[tuple[int, int]]] = {t: [] for t in tables_seen}
        for entity_id, idxs in enumerate(ordered_groups, start=1):
            names = [records[i]["name"] for i in idxs if records[i]["name"]]
            display_name = _pick_display_name(names)
            name_norm = next((records[i]["name_norm"] for i in idxs if records[i]["name_norm"]), "")
            addr_norm = next((records[i]["address_norm"] for i in idxs if records[i]["address_norm"]), "")
            con.execute(
                "INSERT INTO entity (entity_id, name, name_norm, address_norm) VALUES (?, ?, ?, ?)",
                (entity_id, display_name, name_norm, addr_norm),
            )
            for i in idxs:
                rec = records[i]
                link_batch.append((entity_id, rec["table"], rec["row_id"], methods[i]))
                table_updates[rec["table"]].append((entity_id, rec["row_id"]))

        if link_batch:
            con.executemany(
                "INSERT INTO entity_link (entity_id, source_table, row_id, method) VALUES (?, ?, ?, ?)",
                link_batch,
            )
        for t, updates in table_updates.items():
            if updates:
                con.executemany(f"UPDATE {t} SET entity_id = ? WHERE _row_id = ?", updates)

        con.commit()
        return len(ordered_groups)
    finally:
        con.close()

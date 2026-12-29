"""Ingest stage: load fixtures, file drops, bulk downloads, or JSON APIs into SQLite."""

from __future__ import annotations

import concurrent.futures
import csv
import hashlib
import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from .db import open_db, utc_now

USER_AGENT = "public-records-starter/0.2"


def _sql_type(col_type: str) -> str:
    t = str(col_type or "text").strip().lower()
    if t in {"number", "real", "float", "double", "currency"}:
        return "REAL"
    if t in {"int", "integer"}:
        return "INTEGER"
    return "TEXT"


def _safe_ident(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError(f"Unsafe SQL identifier: {name!r}")
    return name


def _render_obj(obj: Any, ctx: dict[str, str]) -> Any:
    if isinstance(obj, str):
        out = obj
        for k, v in ctx.items():
            out = out.replace("{" + k + "}", str(v))
        return out
    if isinstance(obj, list):
        return [_render_obj(x, ctx) for x in obj]
    if isinstance(obj, dict):
        return {k: _render_obj(v, ctx) for k, v in obj.items()}
    return obj


def _extract_path(obj: Any, path: str) -> Any:
    if not path:
        return obj
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit():
            idx = int(part)
            cur = cur[idx] if 0 <= idx < len(cur) else None
        else:
            return None
    return cur


def _coerce_value(val: Any, sql_t: str) -> Any:
    if val is None:
        return None
    if isinstance(val, (dict, list)):
        return json.dumps(val, ensure_ascii=False)
    s = str(val).strip()
    if s == "":
        return "" if sql_t == "TEXT" else None
    if sql_t == "REAL":
        try:
            return float(s.replace(",", "").replace("$", ""))
        except ValueError:
            return None
    if sql_t == "INTEGER":
        try:
            return int(float(s.replace(",", "").replace("$", "")))
        except ValueError:
            return None
    return s


def _geo_context(geography: dict[str, Any]) -> dict[str, str]:
    ctx: dict[str, str] = {}
    for k, v in geography.items():
        if isinstance(v, list):
            ctx[k] = ",".join(str(x) for x in v)
        elif v is not None:
            ctx[k] = str(v)
    return ctx


def _read_csv_bytes(raw: bytes) -> list[dict[str, Any]]:
    text = raw.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    return [dict(row) for row in reader]


def _fetch_url(
    url: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    post_body: dict[str, Any] | None = None,
    timeout: int = 60,
) -> bytes:
    req_headers = {"User-Agent": USER_AGENT, "Accept": "application/json,text/csv,*/*"}
    if headers:
        req_headers.update({str(k): str(v) for k, v in headers.items()})
    data = None
    if method.upper() == "POST":
        data = json.dumps(post_body or {}).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Download failed from {url} (HTTP {e.code}). Check source availability and try again.")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Could not reach {url}: {e.reason}. Check your internet connection or use --offline.")


def _map_records(
    records: list[dict[str, Any]],
    columns: dict[str, str],
    field_map: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        row: dict[str, Any] = {}
        for col in columns:
            if field_map and col in field_map:
                spec = field_map[col]
                if isinstance(spec, list):
                    val = None
                    for candidate in spec:
                        cand_val = _extract_path(rec, str(candidate))
                        if cand_val is not None and str(cand_val).strip() != "":
                            val = cand_val
                            break
                else:
                    val = _extract_path(rec, str(spec))
            else:
                val = rec.get(col)
            row[col] = val
        out.append(row)
    return out


def _hydrate_records(
    records: list[dict[str, Any]],
    hydrate_cfg: dict[str, Any],
    headers: dict[str, str] | None,
) -> list[dict[str, Any]]:
    url_tpl = str(hydrate_cfg.get("url_template") or "").strip()
    merge_paths = [str(p) for p in (hydrate_cfg.get("merge_paths") or []) if str(p).strip()]
    if not url_tpl or not merge_paths:
        return records
    max_items = max(1, int(hydrate_cfg.get("max_items") or 40))
    workers = max(1, int(hydrate_cfg.get("workers") or 4))
    subset = [r for r in records[:max_items] if isinstance(r, dict)]

    def _fetch_one(rec: dict[str, Any]) -> dict[str, Any]:
        flat_ctx = {str(k): str(v) for k, v in rec.items() if v is not None and not isinstance(v, (dict, list))}
        url = _render_obj(url_tpl, flat_ctx)
        merged = dict(rec)
        if "{" in url and "}" in url:
            return merged
        try:
            raw = _fetch_url(url, method="GET", headers=headers, timeout=20)
            payload = json.loads(raw.decode("utf-8", errors="replace"))
        except Exception:
            return merged
        for path in merge_paths:
            extra = _extract_path(payload, path)
            if isinstance(extra, dict):
                for ek, ev in extra.items():
                    if ev is not None and str(ev).strip() != "":
                        # Let hydrated detail fill missing fields without wiping non-empty search fields unless absent
                        if ek not in merged or merged[ek] is None or str(merged[ek]).strip() == "":
                            merged[ek] = ev
        return merged

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_fetch_one, subset))


def _load_source_rows(
    source: dict[str, Any],
    pack_dir: Path,
    home: Path,
    geography: dict[str, Any],
    offline: bool,
) -> tuple[list[dict[str, Any]], str, str]:
    table = str(source["table"])
    kind = str(source.get("kind") or "file_drop").lower()
    columns: dict[str, str] = dict(source.get("columns") or {})
    field_map = source.get("field_map") if isinstance(source.get("field_map"), dict) else None
    ctx = _geo_context(geography)
    url_tpl = str(source.get("url_template") or "")
    resolved_url = _render_obj(url_tpl, ctx) if url_tpl else f"fixture://{table}.csv"

    if offline:
        fpath = pack_dir / "fixtures" / f"{table}.csv"
        if not fpath.is_file():
            raise RuntimeError(f"Offline fixture not found: {fpath}. Add fixtures/{table}.csv to the pack.")
        raw = fpath.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        rows = _read_csv_bytes(raw)
        if not columns and rows:
            columns = {k: "text" for k in rows[0].keys()}
        return _map_records(rows, columns, None), resolved_url, sha

    if kind == "file_drop":
        drop_path = home / "data" / "drop" / f"{table}.csv"
        if not drop_path.is_file():
            raise RuntimeError(
                f"File-drop source '{source['name']}' expects {drop_path}. "
                "Download the official file manually and place it there, or run with --offline."
            )
        raw = drop_path.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        rows = _read_csv_bytes(raw)
        if not columns and rows:
            columns = {k: "text" for k in rows[0].keys()}
        return _map_records(rows, columns, field_map), str(source.get("terms_url") or f"file://{drop_path}"), sha

    if kind == "bulk_download":
        if not resolved_url:
            raise RuntimeError(f"Source '{source['name']}' is missing url_template.")
        raw = _fetch_url(resolved_url, method="GET", headers=source.get("headers"))
        sha = hashlib.sha256(raw).hexdigest()
        fmt = str(source.get("format") or "").lower()
        if fmt == "json" or resolved_url.lower().endswith(".json"):
            payload = json.loads(raw.decode("utf-8", errors="replace"))
            records = _extract_path(payload, str(source.get("json_path") or "")) or []
            if not isinstance(records, list):
                records = []
            return _map_records(records, columns, field_map), resolved_url, sha
        rows = _read_csv_bytes(raw)
        return _map_records(rows, columns, field_map), resolved_url, sha

    if kind == "api":
        if not resolved_url:
            raise RuntimeError(f"Source '{source['name']}' is missing url_template.")
        method = str(source.get("method") or "GET").upper()
        qparams = source.get("query_params")
        if isinstance(qparams, dict) and qparams:
            rendered_qp = {k: str(v) for k, v in _render_obj(qparams, ctx).items() if v is not None and v != ""}
            sep = "&" if "?" in resolved_url else "?"
            resolved_url = resolved_url + sep + urllib.parse.urlencode(rendered_qp)
        post_body = _render_obj(source.get("post_body"), ctx) if source.get("post_body") is not None else None
        raw = _fetch_url(resolved_url, method=method, headers=source.get("headers"), post_body=post_body)
        sha = hashlib.sha256(raw).hexdigest()
        payload = json.loads(raw.decode("utf-8", errors="replace"))
        records = _extract_path(payload, str(source.get("json_path") or ""))
        if records is None:
            records = []
        if isinstance(records, dict):
            records = [records]
        if not isinstance(records, list):
            raise RuntimeError(f"Source '{source['name']}' API response did not contain a list at '{source.get('json_path')}'.")
        if isinstance(source.get("hydrate"), dict):
            records = _hydrate_records(records, source["hydrate"], source.get("headers"))
        return _map_records(records, columns, field_map), resolved_url, sha

    raise RuntimeError(f"Source '{source['name']}' has unsupported kind '{kind}'.")


def run_ingest(home: Path, pack: dict[str, Any], geography: dict[str, Any], offline: bool = False) -> dict[str, int]:
    con = open_db(home)
    fetched_at = utc_now()
    counts: dict[str, int] = {}
    try:
        for source in pack["sources"]:
            src_name = str(source["name"])
            table = _safe_ident(str(source["table"]))
            columns: dict[str, str] = {str(k): str(v) for k, v in (source.get("columns") or {}).items()}
            rows, resolved_url, sha = _load_source_rows(source, pack["path"], home, geography, offline)
            if not columns and rows:
                columns = {str(k): "text" for k in rows[0].keys()}
            col_defs = [f"{_safe_ident(c)} {_sql_type(t)}" for c, t in columns.items()]
            col_defs += ["_row_id INTEGER PRIMARY KEY AUTOINCREMENT", "_fetched_at TEXT", "entity_id INTEGER"]

            con.execute(f"DROP TABLE IF EXISTS {table}")
            con.execute(f"CREATE TABLE {table} ({', '.join(col_defs)})")

            col_names = list(columns.keys())
            sql_types = [_sql_type(columns[c]) for c in col_names]
            placeholders = ", ".join(["?"] * (len(col_names) + 2))
            insert_sql = f"INSERT INTO {table} ({', '.join(col_names)}, _fetched_at, entity_id) VALUES ({placeholders})"

            batch = []
            for row in rows:
                vals = [_coerce_value(row.get(c), st) for c, st in zip(col_names, sql_types)]
                vals.extend([fetched_at, None])
                batch.append(vals)
            if batch:
                con.executemany(insert_sql, batch)

            con.execute("DELETE FROM source_run WHERE source = ?", (src_name,))
            con.execute(
                "INSERT INTO source_run (source, table_name, fetched_at, url, rows, sha256) VALUES (?, ?, ?, ?, ?, ?)",
                (src_name, table, fetched_at, resolved_url, len(batch), sha),
            )
            counts[table] = len(batch)
        con.commit()
    finally:
        con.close()
    return counts

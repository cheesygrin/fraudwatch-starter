"""Pack loading and screen validation."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

DEFAULT_FORBIDDEN = ["nationality", "ethnicity", "religion", "surname_origin"]


class PackError(RuntimeError):
    """Raised when a pack or screen definition is missing or invalid."""


def _parse_scalar(val: str) -> int | float | str:
    s = val.strip()
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d+", s):
        return float(s)
    return s


def parse_params(raw: str) -> dict[str, int | float | str]:
    params: dict[str, int | float | str] = {}
    if not raw.strip():
        return params
    for part in raw.split(","):
        part = part.strip()
        if not part or "=" not in part:
            continue
        k, v = part.split("=", 1)
        params[k.strip()] = _parse_scalar(v)
    return params


def parse_screen_sql(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    headers: dict[str, str] = {}
    sql_lines: list[str] = []
    in_header = True

    for line in text.splitlines():
        stripped = line.strip()
        if in_header and stripped.startswith("--"):
            body = stripped[2:].strip()
            if ":" in body:
                key, val = body.split(":", 1)
                key = key.strip().lower()
                if key in {"screen", "severity", "says", "innocent", "params"}:
                    headers[key] = val.strip()
                    continue
        if in_header and not stripped:
            continue
        in_header = False
        sql_lines.append(line)

    # Strip inline/line comments only for forbidden-input checks.
    sql = "\n".join(sql_lines).strip()
    sql_no_comments = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    sql_no_comments = re.sub(r"--[^\n]*", " ", sql_no_comments)

    severity_raw = headers.get("severity", "1")
    try:
        severity = int(severity_raw)
    except ValueError:
        severity = 1

    return {
        "screen": headers.get("screen") or path.stem,
        "severity": max(1, min(3, severity)),
        "says": headers.get("says", "").strip(),
        "innocent": headers.get("innocent", "").strip(),
        "params": parse_params(headers.get("params", "")),
        "sql": sql,
        "sql_no_comments": sql_no_comments,
        "path": path,
    }


def validate_screen(screen: dict[str, Any], forbidden_inputs: list[str]) -> str | None:
    name = screen["screen"]
    if not screen.get("says"):
        return f"Refusing to run screen '{name}': missing required '-- says:' header line."
    if not screen.get("innocent"):
        return f"Refusing to run screen '{name}': missing required '-- innocent:' header line."
    body = screen.get("sql_no_comments", "")
    if not body.strip():
        return f"Refusing to run screen '{name}': SQL query is empty."
    for term in forbidden_inputs:
        t = str(term).strip()
        if not t:
            continue
        if re.search(rf"\b{re.escape(t)}\b", body, flags=re.I):
            return (
                f"Refusing to run screen '{name}': SQL references forbidden input '{t}'. "
                "Remove that input before running."
            )
    return None


def list_packs(packs_dir: Path) -> list[dict[str, Any]]:
    if not packs_dir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for entry in sorted(packs_dir.iterdir()):
        if not entry.is_dir() or entry.name.startswith("_"):
            continue
        meta_path = entry / "pack.yaml"
        if not meta_path.is_file():
            continue
        meta = yaml.safe_load(meta_path.read_text(encoding="utf-8")) or {}
        if isinstance(meta, dict):
            out.append(
                {
                    "name": str(meta.get("name") or entry.name),
                    "version": str(meta.get("version") or "0.1.0"),
                    "summary": str(meta.get("summary") or "").strip(),
                    "path": entry,
                    "n_sources": len(meta.get("sources") or []),
                    "n_screens": len(meta.get("screens") or []),
                }
            )
    return out


def load_pack(pack_name: str, packs_dir: Path) -> dict[str, Any]:
    pack_dir = packs_dir / pack_name
    meta_path = pack_dir / "pack.yaml"
    if not meta_path.is_file():
        raise PackError(
            f"Pack '{pack_name}' not found in {packs_dir}. Run `fw packs` to see available packs."
        )
    meta = yaml.safe_load(meta_path.read_text(encoding="utf-8")) or {}
    if not isinstance(meta, dict):
        raise PackError(f"Pack '{pack_name}' has an invalid pack.yaml.")

    sources: list[dict[str, Any]] = []
    for src_name in meta.get("sources") or []:
        spath = pack_dir / "sources" / f"{src_name}.yaml"
        if not spath.is_file():
            raise PackError(f"Pack '{pack_name}' is missing source file sources/{src_name}.yaml.")
        sdata = yaml.safe_load(spath.read_text(encoding="utf-8")) or {}
        if not isinstance(sdata, dict):
            raise PackError(f"Source '{src_name}' in pack '{pack_name}' is invalid YAML.")
        sdata.setdefault("name", src_name)
        sources.append(sdata)

    screens: list[dict[str, Any]] = []
    for scr_name in meta.get("screens") or []:
        scpath = pack_dir / "screens" / f"{scr_name}.sql"
        if not scpath.is_file():
            raise PackError(f"Pack '{pack_name}' is missing screen file screens/{scr_name}.sql.")
        screens.append(parse_screen_sql(scpath))

    prompt_path = pack_dir / "prompts" / "challenge.md"
    challenge_prompt = prompt_path.read_text(encoding="utf-8") if prompt_path.is_file() else ""
    reporting_path = pack_dir / "reporting.md"
    reporting_md = reporting_path.read_text(encoding="utf-8") if reporting_path.is_file() else ""

    forbidden = list(meta.get("forbidden_inputs") or DEFAULT_FORBIDDEN)
    settings = dict(meta.get("settings") or {})
    settings.setdefault("min_flags", 2)

    return {
        "name": str(meta.get("name") or pack_name),
        "version": str(meta.get("version") or "0.1.0"),
        "summary": str(meta.get("summary") or "").strip(),
        "geography": dict(meta.get("geography") or {}),
        "settings": settings,
        "forbidden_inputs": forbidden,
        "sources": sources,
        "screens": screens,
        "challenge_prompt": challenge_prompt,
        "reporting_md": reporting_md,
        "path": pack_dir,
    }

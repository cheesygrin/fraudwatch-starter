"""Configuration, paths, and environment helpers."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_CONFIG: dict[str, Any] = {
    "pack": "demo",
    "geography": {"state": "FL"},
    "weekly_cap": 10,
    "context_rows": 20,
    "endpoints": [],
}


def get_home() -> Path:
    env = os.environ.get("FW_HOME", "").strip()
    return Path(env).expanduser().resolve() if env else Path.cwd().resolve()


def get_packs_dir() -> Path:
    env = os.environ.get("FW_PACKS_DIR", "").strip()
    return Path(env).expanduser().resolve() if env else (REPO_ROOT / "packs").resolve()


def load_dotenv(home: Path) -> dict[str, str]:
    """Read KEY=VALUE pairs from $FW_HOME/.env without logging values."""
    env_path = home / ".env"
    values: dict[str, str] = {}
    if not env_path.is_file():
        return values
    for raw in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k:
            values[k] = v
    return values


def get_secret(env_name: str, home: Path) -> str:
    """Resolve an API key from process env first, then $FW_HOME/.env."""
    if not env_name:
        return ""
    val = os.environ.get(env_name, "").strip()
    if val:
        return val
    return load_dotenv(home).get(env_name, "").strip()


def load_config(home: Path) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "pack": DEFAULT_CONFIG["pack"],
        "geography": dict(DEFAULT_CONFIG["geography"]),
        "weekly_cap": DEFAULT_CONFIG["weekly_cap"],
        "context_rows": DEFAULT_CONFIG["context_rows"],
        "endpoints": [],
    }
    path = home / "fraudwatch.config.yaml"
    if not path.is_file():
        return cfg
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError("fraudwatch.config.yaml must contain a YAML mapping.")
    if "pack" in raw and raw["pack"]:
        cfg["pack"] = str(raw["pack"])
    if isinstance(raw.get("geography"), dict):
        cfg["geography"].update(raw["geography"])
    if raw.get("weekly_cap") is not None:
        cfg["weekly_cap"] = int(raw["weekly_cap"])
    if raw.get("context_rows") is not None:
        cfg["context_rows"] = int(raw["context_rows"])
    if isinstance(raw.get("endpoints"), list):
        cfg["endpoints"] = [ep for ep in raw["endpoints"] if isinstance(ep, dict)]
    return cfg


def load_tuning(home: Path) -> dict[str, Any]:
    path = home / "data" / "tuning.json"
    if not path.is_file():
        return {"endpoints": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"endpoints": []}
    except (OSError, json.JSONDecodeError):
        return {"endpoints": []}


def tuning_map(home: Path) -> dict[str, dict[str, Any]]:
    data = load_tuning(home)
    out: dict[str, dict[str, Any]] = {}
    for ep in data.get("endpoints", []):
        if isinstance(ep, dict):
            if ep.get("name"):
                out[str(ep["name"])] = ep
            if ep.get("base_url"):
                out[str(ep["base_url"]).rstrip("/")] = ep
    return out

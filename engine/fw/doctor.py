"""Hardware detection, endpoint health checks, and local model discovery."""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .config import get_secret, load_config
from .db import ensure_dirs

COMMON_LOCAL_ENDPOINTS = [
    ("ollama", "http://127.0.0.1:11434/v1"),
    ("lm-studio", "http://127.0.0.1:1234/v1"),
    ("llama-cpp", "http://127.0.0.1:8080/v1"),
    ("vllm", "http://127.0.0.1:8000/v1"),
]


def _detect_ram_gb() -> float:
    sys_name = platform.system().lower()
    if sys_name == "darwin":
        try:
            out = subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True, timeout=5).strip()
            return round(int(out) / (1024**3), 1)
        except Exception:
            pass
    if sys_name == "linux":
        try:
            for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    return round(kb / (1024**2), 1)
        except Exception:
            pass
    if sys_name == "windows":
        try:
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            return round(stat.ullTotalPhys / (1024**3), 1)
        except Exception:
            pass
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        if pages > 0 and page_size > 0:
            return round((pages * page_size) / (1024**3), 1)
    except (AttributeError, ValueError, OSError):
        pass
    return 0.0


def _detect_gpus(ram_gb: float) -> list[dict[str, Any]]:
    gpus: list[dict[str, Any]] = []
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                text=True,
                timeout=5,
            )
            for line in out.splitlines():
                parts = [p.strip() for p in line.split(",")]
                if len(parts) >= 2:
                    try:
                        mem_gb = round(float(parts[1]) / 1024.0, 1)
                    except ValueError:
                        mem_gb = 0.0
                    gpus.append({"name": parts[0], "memory_gb": mem_gb, "kind": "nvidia"})
        except Exception:
            pass
    if not gpus and platform.system().lower() == "darwin" and platform.machine().lower() in {"arm64", "aarch64"}:
        brand = "Apple Silicon"
        try:
            brand = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True, timeout=5).strip()
        except Exception:
            pass
        gpus.append({"name": brand, "memory_gb": ram_gb, "kind": "apple_unified"})
    return gpus


def _size_class(ram_gb: float, gpus: list[dict[str, Any]]) -> str:
    usable = ram_gb
    nvidia_mem = sum(float(g.get("memory_gb") or 0) for g in gpus if g.get("kind") == "nvidia")
    if nvidia_mem > 0:
        usable = max(usable, nvidia_mem)
    if usable < 8:
        return "hosted_or_tiny"
    if usable < 16:
        return "small"
    if usable < 32:
        return "medium"
    if usable < 64:
        return "large"
    return "very_large"


def probe_endpoint(name: str, base_url: str, api_key: str = "", timeout: float = 2.0) -> dict[str, Any]:
    url = base_url.rstrip("/") + "/models"
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, headers=headers, method="GET")
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
        elapsed_ms = round((time.monotonic() - t0) * 1000.0, 1)
        data = json.loads(raw.decode("utf-8", errors="replace"))
        models = [str(m.get("id")) for m in (data.get("data") or []) if isinstance(m, dict) and m.get("id")]
        return {
            "name": name,
            "base_url": base_url.rstrip("/"),
            "reachable": True,
            "response_ms": elapsed_ms,
            "models": models,
        }
    except Exception as exc:
        return {
            "name": name,
            "base_url": base_url.rstrip("/"),
            "reachable": False,
            "response_ms": None,
            "models": [],
            "error": str(exc),
        }


def run_doctor(home: Path, discover: bool = False) -> dict[str, Any]:
    ensure_dirs(home)
    cfg = load_config(home)
    ram_gb = _detect_ram_gb()
    gpus = _detect_gpus(ram_gb)
    disk_free_gb = round(shutil.disk_usage(home).free / (1024**3), 1)
    size_class = _size_class(ram_gb, gpus)

    endpoints_report: list[dict[str, Any]] = []
    for ep in cfg.get("endpoints") or []:
        base_url = str(ep.get("base_url") or "").strip()
        if not base_url:
            continue
        name = str(ep.get("name") or base_url)
        key = get_secret(str(ep.get("api_key_env") or ""), home)
        endpoints_report.append(probe_endpoint(name, base_url, api_key=key, timeout=3.0))

    info: dict[str, Any] = {
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "cpu_cores": os.cpu_count() or 1,
        "ram_gb": ram_gb,
        "gpus": gpus,
        "disk_free_gb": disk_free_gb,
        "endpoints": endpoints_report,
        "size_class": size_class,
    }

    if discover:
        found: list[dict[str, Any]] = []
        for label, base_url in COMMON_LOCAL_ENDPOINTS:
            res = probe_endpoint(label, base_url, timeout=1.0)
            if res["reachable"]:
                found.append(res)
        info["discovered"] = found

    (home / "data" / "hardware.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    return info


def format_doctor_plain(info: dict[str, Any]) -> str:
    size_desc = {
        "hosted_or_tiny": "use a hosted API or a very small local model",
        "small": "fits a small local model comfortably",
        "medium": "fits a medium local model comfortably",
        "large": "fits a large local model comfortably",
        "very_large": "fits a very large local model comfortably",
    }.get(info["size_class"], info["size_class"])

    lines = [
        "Hardware check",
        f"  System:    {info['os']}",
        f"  CPU cores: {info['cpu_cores']}",
        f"  Memory:    {info['ram_gb']} GB RAM",
        f"  Free disk: {info['disk_free_gb']} GB",
    ]
    if info["gpus"]:
        for g in info["gpus"]:
            kind_note = "unified memory" if g.get("kind") == "apple_unified" else f"{g.get('memory_gb')} GB VRAM"
            lines.append(f"  Graphics:  {g['name']} - {kind_note}")
    else:
        lines.append("  Graphics:  no dedicated GPU detected (CPU or hosted API)")
    lines.append(f"  Model fit: {info['size_class']} ({size_desc})")

    eps = info.get("endpoints") or []
    if eps:
        lines.append("Configured model endpoints:")
        for ep in eps:
            if ep["reachable"]:
                m = ", ".join(ep["models"][:3]) if ep["models"] else "none listed"
                lines.append(f"  - {ep['name']}: reachable in {ep['response_ms']} ms (models: {m})")
            else:
                lines.append(f"  - {ep['name']}: not reachable ({ep['base_url']})")
    else:
        lines.append("Configured model endpoints: none yet.")

    if "discovered" in info:
        found = info["discovered"]
        if found:
            lines.append("Local model servers found on this computer:")
            for ep in found:
                m = ", ".join(ep["models"][:5]) if ep["models"] else "no models loaded"
                lines.append(f"  - {ep['name']} at {ep['base_url']} (models: {m})")
        else:
            lines.append("Local model servers found on this computer: none running on common ports.")

    return "\n".join(lines)

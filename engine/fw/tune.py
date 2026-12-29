"""Measured concurrency and timeout tuning for model endpoints."""

from __future__ import annotations

import concurrent.futures
import json
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

from .config import get_secret, load_config
from .db import ensure_dirs, utc_now

CONCURRENCY_LEVELS = (1, 2, 4, 8)
BENCH_PROMPT = (
    "You are reviewing a public-records flag. Reply in two short sentences: "
    "give one innocent explanation and end with 'verdict: explained'."
)


def _send_bench_online(base_url: str, model: str, api_key: str, timeout_s: float = 60.0) -> tuple[int, float]:
    url = base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": BENCH_PROMPT}],
        "max_tokens": 96,
        "temperature": 0,
    }
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read()
    elapsed = max(0.001, time.monotonic() - t0)
    data = json.loads(raw.decode("utf-8", errors="replace"))
    usage = data.get("usage") or {}
    tokens = int(usage.get("completion_tokens") or 0)
    if tokens <= 0:
        text = ""
        choices = data.get("choices") or []
        if choices and isinstance(choices[0], dict):
            text = str((choices[0].get("message") or {}).get("content") or "")
        tokens = max(1, len(text.split()))
    return tokens, elapsed


def _send_bench_offline(level: int) -> tuple[int, float]:
    """Simulated in-process endpoint: zero network calls."""
    # Scales throughput up cleanly through 4x, then plateaus at 8x.
    simulated_tps = {1: 42.0, 2: 78.0, 4: 132.0, 8: 136.0}.get(level, 42.0)
    tokens = 64
    per_req_s = (tokens * level) / simulated_tps
    time.sleep(0.005)
    return tokens, per_req_s


def _tune_one(
    name: str,
    base_url: str,
    model: str,
    call_fn: Callable[[int], tuple[int, float]],
) -> dict[str, Any]:
    best_level = 1
    best_tps = 0.0
    best_slowest = 1.0
    prev_tps = 0.0
    reason = "single request baseline"
    measurements: list[dict[str, Any]] = []

    for level in CONCURRENCY_LEVELS:
        errors = 0
        latencies: list[float] = []
        total_tokens = 0
        wall_t0 = time.monotonic()

        with concurrent.futures.ThreadPoolExecutor(max_workers=level) as pool:
            futs = [pool.submit(call_fn, level) for _ in range(level)]
            for fut in concurrent.futures.as_completed(futs):
                try:
                    toks, lat = fut.result()
                    total_tokens += toks
                    latencies.append(lat)
                except Exception:
                    errors += 1

        wall_s = max(sum(latencies) / max(1, level), time.monotonic() - wall_t0, 0.001)
        tps = round(total_tokens / wall_s, 1) if latencies else 0.0
        slowest = round(max(latencies) if latencies else 0.0, 2)
        measurements.append(
            {
                "parallel": level,
                "tokens_per_s": tps,
                "slowest_s": slowest,
                "errors": errors,
            }
        )

        if errors > 0:
            reason = f"stopped at parallel {level} after {errors} error(s)"
            break
        if level == 1:
            best_level, best_tps, best_slowest, prev_tps = level, tps, slowest, tps
            continue
        gain = (tps - prev_tps) / prev_tps if prev_tps > 0 else 1.0
        if gain < 0.10:
            reason = f"stopped at parallel {level} because throughput rose less than 10 percent"
            break
        best_level, best_tps, best_slowest, prev_tps = level, tps, slowest, tps
        reason = f"scaled cleanly up to parallel {level}"

    timeout_s = max(60, int(round(3.0 * best_slowest)))
    return {
        "name": name,
        "base_url": base_url,
        "model": model,
        "parallel": best_level,
        "timeout_s": timeout_s,
        "tokens_per_s": best_tps,
        "measured_at": utc_now(),
        "reason": reason,
        "measurements": measurements,
    }


def run_tune(home: Path, offline: bool = False) -> tuple[dict[str, Any], str]:
    ensure_dirs(home)
    results: list[dict[str, Any]] = []

    if offline:
        results.append(
            _tune_one(
                name="offline-demo",
                base_url="offline://simulated",
                model="simulated-local",
                call_fn=_send_bench_offline,
            )
        )
    else:
        cfg = load_config(home)
        endpoints = cfg.get("endpoints") or []
        if not endpoints:
            raise RuntimeError(
                "No model endpoints are configured in fraudwatch.config.yaml. "
                "Add an endpoint first, or run `fw tune --offline` to test tuning."
            )
        for ep in endpoints:
            base_url = str(ep.get("base_url") or "").strip()
            model = str(ep.get("model") or "").strip()
            name = str(ep.get("name") or base_url)
            api_key = get_secret(str(ep.get("api_key_env") or ""), home)
            if not base_url or not model:
                continue
            results.append(
                _tune_one(
                    name=name,
                    base_url=base_url.rstrip("/"),
                    model=model,
                    call_fn=lambda _lvl, bu=base_url, md=model, ak=api_key: _send_bench_online(bu, md, ak),
                )
            )
        if not results:
            raise RuntimeError("No valid endpoints found in fraudwatch.config.yaml.")

    payload = {"endpoints": results, "measured_at": utc_now(), "offline": offline}
    (home / "data" / "tuning.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    lines = []
    for r in results:
        lines.append(
            f"Endpoint '{r['name']}' was measured at parallel {r['parallel']} "
            f"({r['tokens_per_s']} tokens/s, timeout {r['timeout_s']} s); {r['reason']}."
        )
    lines.append("Re-run `fw tune` whenever you change hardware or switch models.")
    return payload, "\n".join(lines)

"""Challenge stage: adversarial AI review trying to explain each lead innocently."""

from __future__ import annotations

import concurrent.futures
import json
import re
import time
import urllib.request
from pathlib import Path
from typing import Any

from .config import get_secret, load_config, tuning_map
from .db import open_db, table_exists, utc_now
from .doctor import probe_endpoint

VERDICT_RE = re.compile(r"\bverdict\s*:\s*(explained|survived)\b", re.I)


def _build_evidence(con, entity_id: int, context_rows: int) -> dict[str, Any]:
    ent = con.execute("SELECT entity_id, name, name_norm, address_norm FROM entity WHERE entity_id = ?", (entity_id,)).fetchone()
    flags = [
        dict(r)
        for r in con.execute(
            "SELECT screen, severity, value, evidence_table, evidence_key, says, innocent "
            "FROM flag WHERE entity_id = ? ORDER BY severity DESC, screen",
            (entity_id,),
        ).fetchall()
    ]
    raw_rows: list[dict[str, Any]] = []
    seen_tables: set[str] = set()
    for f in flags:
        tbl = f["evidence_table"]
        if tbl in seen_tables or not table_exists(con, tbl):
            continue
        seen_tables.add(tbl)
        cols = [r[1] for r in con.execute(f"PRAGMA table_info({tbl})").fetchall()]
        if "entity_id" in cols:
            qrows = con.execute(f"SELECT * FROM {tbl} WHERE entity_id = ? LIMIT ?", (entity_id, context_rows)).fetchall()
            for qr in qrows:
                d = dict(qr)
                d["_table"] = tbl
                raw_rows.append(d)
                if len(raw_rows) >= context_rows:
                    break
        if len(raw_rows) >= context_rows:
            break
    return {"entity": dict(ent) if ent else {"entity_id": entity_id}, "flags": flags, "evidence_rows": raw_rows}


def _offline_stub(evidence: dict[str, Any], min_flags: int) -> dict[str, Any]:
    distinct_screens = {f["screen"] for f in evidence["flags"]}
    survived = len(distinct_screens) >= min_flags
    flag_reviews = []
    seen = set()
    for f in evidence["flags"]:
        if f["screen"] in seen:
            continue
        seen.add(f["screen"])
        flag_reviews.append(
            {
                "screen": f["screen"],
                "innocent_explanation": f["innocent"],
                "ruled_out_by_evidence": "yes" if survived else "no",
                "reason": (
                    "Other independent flags remain on the same organization in the offline demonstration data."
                    if survived
                    else "Fewer than the minimum number of independent screens triggered."
                ),
            }
        )
    return {
        "mode": "offline_stub",
        "verdict": "survived" if survived else "explained",
        "flags": flag_reviews,
        "would_settle_it": (
            "Original primary agency filing, contract or award agreement, and supporting invoices or correspondence."
        ),
    }


def _call_chat(ep: dict[str, Any], prompt: str, evidence: dict[str, Any], timeout_s: float) -> str:
    url = ep["base_url"].rstrip("/") + "/chat/completions"
    user_msg = (
        f"{prompt.strip()}\n\n"
        f"Subject: {evidence['entity'].get('name', 'Unknown')}\n\n"
        f"Flags:\n{json.dumps(evidence['flags'], indent=2)}\n\n"
        f"Evidence rows:\n{json.dumps(evidence['evidence_rows'], indent=2)}"
    )
    payload = {
        "model": ep["model"],
        "messages": [
            {"role": "system", "content": "Evaluate only the supplied evidence. Argue for the innocent explanation first."},
            {"role": "user", "content": user_msg},
        ],
        "temperature": 0,
    }
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if ep.get("api_key"):
        headers["Authorization"] = f"Bearer {ep['api_key']}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read()
    data = json.loads(raw.decode("utf-8", errors="replace"))
    choices = data.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        return ""
    return str((choices[0].get("message") or {}).get("content") or "")


def _parse_verdict(text: str) -> str | None:
    m = VERDICT_RE.search(text or "")
    return m.group(1).lower() if m else None


def _challenge_with_retries(
    ep: dict[str, Any],
    prompt: str,
    evidence: dict[str, Any],
) -> tuple[str | None, dict[str, Any] | None]:
    timeout_s = float(ep.get("timeout_s") or 120.0)
    last_reply = ""
    for attempt in range(3):
        try:
            reply = _call_chat(ep, prompt, evidence, timeout_s)
            last_reply = reply
            verdict = _parse_verdict(reply)
            if verdict:
                return verdict, {
                    "mode": "model",
                    "endpoint": ep["name"],
                    "model": ep["model"],
                    "verdict": verdict,
                    "raw_reply": reply,
                    "flags": [
                        {
                            "screen": f["screen"],
                            "innocent_explanation": f["innocent"],
                            "ruled_out_by_evidence": "cannot tell",
                            "reason": "See raw model review reply.",
                        }
                        for f in evidence["flags"]
                    ],
                    "would_settle_it": "Verify the primary source documents named in the model review.",
                }
        except Exception:
            if attempt < 2:
                time.sleep(0.5 * (2**attempt))
    return None, ({"raw_reply": last_reply} if last_reply else None)


def run_challenge(home: Path, pack: dict[str, Any], offline: bool = False) -> tuple[int, int, str | None]:
    cfg = load_config(home)
    min_flags = int(pack.get("settings", {}).get("min_flags", 2))
    context_rows = int(cfg.get("context_rows") or 20)
    prompt = pack.get("challenge_prompt") or "Try to explain each flag innocently and end with verdict: explained | survived."

    con = open_db(home)
    now = utc_now()
    survived = 0
    explained = 0
    try:
        leads = con.execute(
            "SELECT entity_id, n_screens FROM lead WHERE status = 'queued' ORDER BY n_screens DESC, max_severity DESC, entity_id ASC"
        ).fetchall()
        if not leads:
            return 0, 0, None

        if offline:
            for r in leads:
                eid = int(r["entity_id"])
                ev = _build_evidence(con, eid, context_rows)
                res = _offline_stub(ev, min_flags)
                status = res["verdict"]
                con.execute(
                    "UPDATE lead SET status = ?, challenge_json = ?, updated_at = ? WHERE entity_id = ?",
                    (status, json.dumps(res, indent=2), now, eid),
                )
                if status == "survived":
                    survived += 1
                else:
                    explained += 1
            con.commit()
            return survived, explained, None

        # Online mode: check health of configured endpoints before dispatching.
        tmap = tuning_map(home)
        raw_eps = cfg.get("endpoints") or []
        healthy_eps: list[dict[str, Any]] = []
        for ep in raw_eps:
            base_url = str(ep.get("base_url") or "").strip().rstrip("/")
            if not base_url:
                continue
            name = str(ep.get("name") or base_url)
            model = str(ep.get("model") or "local-model")
            api_key = get_secret(str(ep.get("api_key_env") or ""), home)
            if not probe_endpoint(name, base_url, api_key=api_key, timeout=3.0)["reachable"]:
                continue
            tuned = tmap.get(name) or tmap.get(base_url) or {}
            parallel = max(1, int(tuned.get("parallel") or 1))
            timeout_s = max(60, int(tuned.get("timeout_s") or 120))
            healthy_eps.append(
                {
                    "name": name,
                    "base_url": base_url,
                    "model": model,
                    "api_key": api_key,
                    "parallel": parallel,
                    "timeout_s": timeout_s,
                }
            )

        if not healthy_eps:
            return (
                0,
                0,
                "No healthy model endpoints are reachable right now; all leads stayed queued so you can resume later.",
            )

        evidences = [(int(r["entity_id"]), _build_evidence(con, int(r["entity_id"]), context_rows)) for r in leads]
        max_workers = sum(ep["parallel"] for ep in healthy_eps)

        def _work(idx: int, eid: int, ev: dict[str, Any]) -> tuple[int, str | None, dict[str, Any] | None]:
            # Try assigned endpoint first, then fail over across other healthy endpoints.
            order = [healthy_eps[(idx + offset) % len(healthy_eps)] for offset in range(len(healthy_eps))]
            for ep in order:
                if not probe_endpoint(ep["name"], ep["base_url"], api_key=ep["api_key"], timeout=2.0)["reachable"]:
                    continue
                verdict, data = _challenge_with_retries(ep, prompt, ev)
                if verdict and data:
                    return eid, verdict, data
            return eid, None, None

        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
            futs = [pool.submit(_work, i, eid, ev) for i, (eid, ev) in enumerate(evidences)]
            for fut in concurrent.futures.as_completed(futs):
                eid, verdict, data = fut.result()
                if verdict and data:
                    con.execute(
                        "UPDATE lead SET status = ?, challenge_json = ?, updated_at = ? WHERE entity_id = ?",
                        (verdict, json.dumps(data, indent=2), now, eid),
                    )
                    if verdict == "survived":
                        survived += 1
                    else:
                        explained += 1
        con.commit()
        return survived, explained, None
    finally:
        con.close()

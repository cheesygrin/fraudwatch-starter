"""Packet generation and zero-network local HTML review viewer."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

from .config import REPO_ROOT, load_config
from .db import current_iso_week, ensure_dirs, open_db, utc_now

FALLBACK_CHECKLIST = [
    "- [ ] I opened every source link and the numbers in the packet match the source.",
    "- [ ] I read the innocent explanations and can say why each one does not account for the flags.",
    "- [ ] At least two independent flags support this lead.",
    "- [ ] The packet describes records and behavior only.",
    "- [ ] The packet states facts and questions, not conclusions about guilt.",
    "- [ ] I am filing with the one channel that handles this kind of matter, and I am not filing the same lead twice.",
    "- [ ] I would be comfortable if the subject, an investigator, and a judge all read this exactly as written.",
]

ACCUSING_RE = re.compile(r"\b(fraud|fraudster|guilty|criminal|scam|illegal)\b", re.I)


def _slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:48] or "entity"


def _load_checklist() -> list[str]:
    gr_path = REPO_ROOT / "docs" / "GROUND_RULES.md"
    if gr_path.is_file():
        lines = [ln.strip() for ln in gr_path.read_text(encoding="utf-8").splitlines() if ln.strip().startswith("- [ ]")]
        if len(lines) >= 7:
            return lines[:7]
    return list(FALLBACK_CHECKLIST)


def _sanitize_neutral(text: str) -> str:
    """Keep generated packets strictly neutral and free of accusing language."""
    return ACCUSING_RE.sub("anomaly", text)


def _format_packet_md(
    entity_name: str,
    entity_id: int,
    flags: list[dict[str, Any]],
    source_runs: dict[str, dict[str, Any]],
    challenge_data: dict[str, Any],
    checklist: list[str],
    created_at: str,
) -> str:
    lines = [
        f"# {entity_name}",
        "",
        f"Entity ID: {entity_id}  ",
        f"Generated: {created_at}  ",
        "",
        "This packet is a lead for human review and is not a finding of wrongdoing.",
        "",
        "## What the records show",
        "",
    ]

    for f in flags:
        sr = source_runs.get(f["evidence_table"], {})
        url = sr.get("url") or "local fixture"
        fetched = sr.get("fetched_at") or "unknown date"
        val = f["value"]
        val_str = f"{val:,.2f}" if isinstance(val, (int, float)) else str(val)
        says_clean = _sanitize_neutral(str(f["says"]))
        lines.append(
            f"- **{f['screen']}** (severity {f['severity']}, value {val_str}): {says_clean} "
            f"Source: `{f['evidence_table']}` row `{f['evidence_key']}` — {url} (retrieved {fetched})."
        )

    lines += ["", "## Innocent explanations considered", ""]
    reviewed_by_screen = {
        str(item.get("screen")): item
        for item in (challenge_data.get("flags") or [])
        if isinstance(item, dict)
    }
    seen_screens: set[str] = set()
    for f in flags:
        scr = f["screen"]
        if scr in seen_screens:
            continue
        seen_screens.add(scr)
        rev = reviewed_by_screen.get(scr, {})
        innocent = _sanitize_neutral(str(rev.get("innocent_explanation") or f["innocent"]))
        ruled_out = rev.get("ruled_out_by_evidence") or "cannot tell"
        reason = _sanitize_neutral(str(rev.get("reason") or "Review the primary source records directly."))
        lines.append(f"- **{scr}**: {innocent} Ruled out by available records: {ruled_out}. {reason}")

    lines += [
        "",
        "## What is not known",
        "",
        "- Automated public records do not include internal contracts, amendments, subcontracts, or private correspondence.",
        "- Missing or delayed registry updates can make an active organization appear newly formed or inactive.",
        "- A reviewer must confirm every figure against the original official record before drawing any conclusion.",
        "",
        "## What would settle it",
        "",
        _sanitize_neutral(
            str(
                challenge_data.get("would_settle_it")
                or "The original primary agency filing, signed agreement, and corresponding payment documentation."
            )
        ),
        "",
        "## Review checklist",
        "",
    ]
    lines.extend(checklist)
    lines.append("")
    return "\n".join(lines)


def run_packet(home: Path, weekly_cap: int | None = None) -> tuple[int, int]:
    ensure_dirs(home)
    cfg = load_config(home)
    cap = int(weekly_cap if weekly_cap is not None else cfg.get("weekly_cap", 10))
    week = current_iso_week()
    checklist = _load_checklist()

    con = open_db(home)
    created = 0
    held = 0
    try:
        already_this_week = con.execute("SELECT count(*) FROM packet WHERE week = ?", (week,)).fetchone()[0]
        remaining = max(0, cap - int(already_this_week))

        source_runs = {
            r["table_name"]: dict(r)
            for r in con.execute("SELECT source, table_name, fetched_at, url FROM source_run").fetchall()
        }

        survivors = con.execute(
            "SELECT l.entity_id, e.name, l.n_screens, l.max_severity, l.challenge_json "
            "FROM lead l JOIN entity e USING (entity_id) "
            "WHERE l.status = 'survived' "
            "ORDER BY l.n_screens DESC, l.max_severity DESC, l.entity_id ASC"
        ).fetchall()

        for row in survivors:
            eid = int(row["entity_id"])
            if con.execute("SELECT 1 FROM packet WHERE entity_id = ?", (eid,)).fetchone():
                continue
            if remaining <= 0:
                held += 1
                continue

            flags = [
                dict(f)
                for f in con.execute(
                    "SELECT screen, severity, value, evidence_table, evidence_key, says, innocent "
                    "FROM flag WHERE entity_id = ? ORDER BY severity DESC, screen, evidence_key",
                    (eid,),
                ).fetchall()
            ]
            try:
                challenge_data = json.loads(row["challenge_json"] or "{}")
            except json.JSONDecodeError:
                challenge_data = {}

            now = utc_now()
            md = _format_packet_md(
                entity_name=str(row["name"]),
                entity_id=eid,
                flags=flags,
                source_runs=source_runs,
                challenge_data=challenge_data,
                checklist=checklist,
                created_at=now,
            )

            fname = f"{eid}-{_slugify(str(row['name']))}.md"
            out_path = home / "packets" / "unreviewed" / fname
            out_path.write_text(md, encoding="utf-8")

            rel_path = str(out_path.relative_to(home))
            con.execute(
                "INSERT INTO packet (entity_id, path, week, created_at) VALUES (?, ?, ?, ?)",
                (eid, rel_path, week, now),
            )
            con.execute("UPDATE lead SET status = 'packeted', updated_at = ? WHERE entity_id = ?", (now, eid))
            created += 1
            remaining -= 1

        con.commit()
        return created, held
    finally:
        con.close()


def render_review_html(home: Path) -> Path:
    """Write a self-contained, zero-network local HTML viewer at packets/review.html."""
    ensure_dirs(home)
    con = open_db(home)
    try:
        rows = con.execute(
            "SELECT p.packet_id, p.entity_id, p.path, p.week, p.created_at, e.name, l.status, l.n_screens, l.max_severity "
            "FROM packet p JOIN entity e USING (entity_id) JOIN lead l USING (entity_id) "
            "ORDER BY l.n_screens DESC, l.max_severity DESC, p.packet_id ASC"
        ).fetchall()
        items = []
        for r in rows:
            fpath = home / str(r["path"])
            body = fpath.read_text(encoding="utf-8", errors="replace") if fpath.is_file() else "(packet file not found)"
            items.append(
                {
                    "packet_id": int(r["packet_id"]),
                    "entity_id": int(r["entity_id"]),
                    "name": str(r["name"]),
                    "status": str(r["status"]),
                    "n_screens": int(r["n_screens"]),
                    "max_severity": int(r["max_severity"]),
                    "week": str(r["week"]),
                    "created_at": str(r["created_at"]),
                    "path": str(r["path"]),
                    "markdown": body,
                }
            )
    finally:
        con.close()

    data_json = json.dumps(items).replace("</", "<\\/")
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Local Packet Review</title>
<style>
  :root {{ --bg:#f6f7f9; --card:#fff; --ink:#1c2330; --muted:#5a6577; --line:#dde2ea; --accent:#1d4ed8; --ok:#15803d; --warn:#b45309; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; font-family: system-ui, -apple-system, sans-serif; background:var(--bg); color:var(--ink); line-height:1.5; }}
  header {{ background:var(--card); border-bottom:1px solid var(--line); padding:16px 24px; display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:12px; }}
  header h1 {{ margin:0; font-size:18px; }}
  .banner {{ font-size:13px; color:var(--warn); font-weight:600; }}
  .tabs {{ display:flex; gap:8px; padding:12px 24px; background:var(--card); border-bottom:1px solid var(--line); }}
  .tab {{ border:1px solid var(--line); background:#fff; padding:6px 14px; border-radius:999px; cursor:pointer; font-size:14px; }}
  .tab.active {{ background:var(--accent); color:#fff; border-color:var(--accent); }}
  main {{ max-width:960px; margin:20px auto; padding:0 16px 48px; }}
  .card {{ background:var(--card); border:1px solid var(--line); border-radius:10px; padding:20px; margin-bottom:16px; }}
  .card-head {{ display:flex; flex-wrap:wrap; justify-content:space-between; gap:10px; align-items:center; border-bottom:1px solid var(--line); padding-bottom:10px; margin-bottom:12px; }}
  .meta {{ color:var(--muted); font-size:13px; }}
  .badge {{ display:inline-block; font-size:12px; padding:2px 8px; border-radius:999px; background:#eef2ff; color:var(--accent); margin-left:6px; }}
  pre {{ white-space:pre-wrap; word-break:break-word; font-family: ui-monospace, SFMono-Regular, monospace; font-size:13px; background:#f9fafb; border:1px solid var(--line); border-radius:8px; padding:12px; margin:10px 0; }}
  .checklist label {{ display:block; margin:6px 0; font-size:14px; cursor:pointer; }}
  .actions {{ display:flex; flex-wrap:wrap; gap:8px; margin-top:12px; }}
  button.btn {{ border:1px solid var(--line); background:#fff; padding:6px 12px; border-radius:6px; cursor:pointer; font-size:13px; }}
  button.btn:hover {{ border-color:var(--accent); }}
  .empty {{ color:var(--muted); text-align:center; padding:32px; }}
</style>
</head>
<body>
<header>
  <h1>Local Packet Review</h1>
  <span class="banner">Leads for human review only — not a finding of wrongdoing. Nothing leaves this computer.</span>
</header>
<div class="tabs">
  <button class="tab active" data-tab="packeted">Unreviewed</button>
  <button class="tab" data-tab="reviewed">Reviewed</button>
  <button class="tab" data-tab="dismissed">Dismissed</button>
</div>
<main id="app"></main>
<script>
const PACKETS = {data_json};
let activeTab = "packeted";
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}}[c]));
function linkify(text) {{
  return esc(text).replace(/(https?:\/\/[^\s)]+)/g, '<a href="$1" target="_blank" rel="noopener noreferrer">$1</a>');
}}
function checklistLines(md) {{
  return md.split("\\n").filter((ln) => ln.startsWith("- [ ] "));
}}
function copyCmd(cmd, btn) {{
  if (navigator.clipboard) {{
    navigator.clipboard.writeText(cmd).then(() => {{ btn.textContent = "Copied!"; setTimeout(() => btn.textContent = cmd, 1500); }});
  }} else {{
    prompt("Copy command:", cmd);
  }}
}}
function render() {{
  const root = document.getElementById("app");
  const filtered = PACKETS.filter((p) => p.status === activeTab);
  if (!filtered.length) {{
    root.innerHTML = '<div class="empty">No packets in this tab yet.</div>';
    return;
  }}
  root.innerHTML = filtered.map((p) => {{
    const checks = checklistLines(p.markdown).map((ln, idx) => {{
      const key = "fw-check-" + p.packet_id + "-" + idx;
      const checked = localStorage.getItem(key) === "1" ? "checked" : "";
      return `<label><input type="checkbox" data-key="${{key}}" ${{checked}}> ${{esc(ln.slice(6))}}</label>`;
    }}).join("");
    const bodyOnly = p.markdown.split("## Review checklist")[0];
    const keepCmd = `fw review keep ${{p.packet_id}}`;
    const dismissCmd = `fw review dismiss ${{p.packet_id}}`;
    return `<article class="card">
      <div class="card-head">
        <div><strong>#${{p.packet_id}} ${{esc(p.name)}}</strong><span class="badge">${{p.n_screens}} screens</span><span class="badge">severity ${{p.max_severity}}</span></div>
        <div class="meta">${{esc(p.week)}} &middot; ${{esc(p.path)}}</div>
      </div>
      <pre>${{linkify(bodyOnly)}}</pre>
      <div class="checklist"><strong>Human review checklist (saved locally in this browser)</strong>${{checks}}</div>
      <div class="actions">
        <button class="btn" data-copy="${{esc(keepCmd)}}">Copy: ${{esc(keepCmd)}}</button>
        <button class="btn" data-copy="${{esc(dismissCmd)}}">Copy: ${{esc(dismissCmd)}}</button>
      </div>
    </article>`;
  }}).join("");
  root.querySelectorAll('input[type="checkbox"]').forEach((el) => {{
    el.addEventListener("change", () => localStorage.setItem(el.dataset.key, el.checked ? "1" : "0"));
  }});
  root.querySelectorAll("button[data-copy]").forEach((btn) => {{
    btn.addEventListener("click", () => copyCmd(btn.dataset.copy, btn));
  }});
}}
document.querySelectorAll(".tab").forEach((t) => {{
  t.addEventListener("click", () => {{
    document.querySelectorAll(".tab").forEach((x) => x.classList.remove("active"));
    t.classList.add("active");
    activeTab = t.dataset.tab;
    render();
  }});
}});
render();
</script>
</body>
</html>
"""
    out = home / "packets" / "review.html"
    out.write_text(page, encoding="utf-8")
    return out

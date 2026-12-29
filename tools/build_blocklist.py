#!/usr/bin/env python3
"""build_blocklist: collect private terms from your own data so leakcheck can block them.

Point it at the files and folders that hold your real work: databases, CSV exports,
JSON, notes, drafts. It writes one term per line to a file you keep OUTSIDE any repo.

  python tools/build_blocklist.py ~/private/leads.db ~/private/drafts --out ~/private/blocklist.txt

What it collects:
  - From SQLite, CSV/TSV, JSON/JSONL: every text value that looks specific
    (two or more words, or contains a run of digits).
  - From text and Markdown: runs of capitalized words (names of people, companies,
    places), street addresses, emails, phone numbers, EINs.

It errs toward collecting too much. Review the output, delete terms that are too
generic, and add anything it missed by hand. Use --stoplist to drop known-generic
terms on every run.

No dependencies beyond the Python standard library.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import sys
from pathlib import Path

DB_EXT = {".db", ".sqlite", ".sqlite3"}
TABLE_EXT = {".csv", ".tsv"}
JSON_EXT = {".json", ".jsonl", ".ndjson"}
TEXT_EXT = {".txt", ".md", ".markdown", ".log", ".html", ".htm", ".yaml", ".yml"}

CAP_RUN = re.compile(
    r"\b(?:[A-Z][A-Za-z0-9&'.-]+|[A-Z]{2,})(?:[ ,]+(?:of|and|the|de|la|&|[A-Z][A-Za-z0-9&'.-]+|[A-Z]{2,})){1,7}"
)
ADDRESS = re.compile(
    r"\b\d{1,6}\s+(?:[NSEW]\.?\s+)?[A-Za-z0-9.' -]{2,40}?\s"
    r"(?:St|Street|Ave|Avenue|Blvd|Boulevard|Rd|Road|Dr|Drive|Ln|Lane|Hwy|Highway|Way|Ct|Court|"
    r"Pl|Place|Pkwy|Parkway|Cir|Circle|Trl|Trail|Ter|Terrace)\b\.?",
    re.I,
)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<![\d.-])(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?![\d-])")
IDNUM = re.compile(r"(?<![\d-])\d{2}-\d{7}(?![\d-])|(?<!\d)\d{9,12}(?!\d)")


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def specific(value: str) -> bool:
    """Keep values that are unlikely to be generic words."""
    n = norm(value)
    if len(n) < 6 or len(n) > 120:
        return False
    if re.search(r"\d{5,}", n.replace(" ", "")):
        return True
    return len(n.split()) >= 2


def from_value(v, out: set):
    if isinstance(v, str):
        v = v.strip()
        if specific(v):
            out.add(v)
        for rx in (EMAIL, PHONE, IDNUM):
            out.update(m.group(0) for m in rx.finditer(v))
    elif isinstance(v, dict):
        for x in v.values():
            from_value(x, out)
    elif isinstance(v, list):
        for x in v:
            from_value(x, out)


def from_sqlite(path: Path, out: set):
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for t in tables:
            for row in con.execute(f'SELECT * FROM "{t}"'):
                for v in row:
                    from_value(v, out)
    finally:
        con.close()


def from_table(path: Path, out: set):
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    with open(path, newline="", encoding="utf-8", errors="replace") as fh:
        reader = csv.reader(fh, delimiter=delim)
        next(reader, None)  # header row holds column names, not private values
        for row in reader:
            for v in row:
                from_value(v, out)


def from_json(path: Path, out: set):
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() == ".json":
        try:
            from_value(json.loads(text), out)
            return
        except json.JSONDecodeError:
            pass
    for line in text.splitlines():
        line = line.strip()
        if line:
            try:
                from_value(json.loads(line), out)
            except json.JSONDecodeError:
                from_text_str(line, out)


def from_text_str(text: str, out: set):
    for rx in (CAP_RUN, ADDRESS, EMAIL, PHONE, IDNUM):
        for m in rx.finditer(text):
            t = m.group(0).strip(" ,.")
            if rx in (EMAIL, PHONE, IDNUM) or specific(t):
                out.add(t)


def walk(paths: list[str]):
    for p in paths:
        p = Path(p).expanduser()
        if p.is_dir():
            yield from (f for f in sorted(p.rglob("*")) if f.is_file() and ".git" not in f.parts)
        elif p.is_file():
            yield p
        else:
            print(f"skip (not found): {p}", file=sys.stderr)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Collect private terms for leakcheck.")
    ap.add_argument("paths", nargs="+", help="private files or folders to read")
    ap.add_argument("--out", required=True, help="where to write the blocklist (outside any repo)")
    ap.add_argument("--stoplist", help="file of terms to always leave out, one per line")
    args = ap.parse_args(argv)

    terms: set[str] = set()
    counts = {"read": 0, "skipped": 0}
    for f in walk(args.paths):
        ext = f.suffix.lower()
        try:
            if ext in DB_EXT:
                from_sqlite(f, terms)
            elif ext in TABLE_EXT:
                from_table(f, terms)
            elif ext in JSON_EXT:
                from_json(f, terms)
            elif ext in TEXT_EXT:
                from_text_str(f.read_text(encoding="utf-8", errors="replace"), terms)
            else:
                counts["skipped"] += 1
                continue
            counts["read"] += 1
        except Exception as e:  # keep going; one bad file should not hide the rest
            print(f"skip ({type(e).__name__}): {f}", file=sys.stderr)
            counts["skipped"] += 1

    stop = set()
    if args.stoplist:
        stop = {norm(x) for x in Path(args.stoplist).expanduser().read_text(encoding="utf-8").splitlines()}
    by_norm = {}
    for t in terms:
        n = norm(t)
        if n and n not in stop:
            by_norm.setdefault(n, t)

    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(sorted(by_norm.values(), key=str.lower)) + "\n", encoding="utf-8")
    print(f"Wrote {len(by_norm)} terms to {out}")
    print(f"Files read: {counts['read']}. Skipped (unsupported or unreadable): {counts['skipped']}.")
    print("Review the list, then keep it out of every repo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

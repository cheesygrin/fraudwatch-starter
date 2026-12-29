#!/usr/bin/env python3
"""leakcheck: fail if private terms, secrets, or personal identifiers appear in a repo.

Two kinds of checks:

  patterns   Built-in shapes: API keys, private keys, emails, phone numbers, EINs,
             SSNs, internal hostnames, private IPs, home-folder paths.
  blocklist  Your own list of private terms (names, addresses, IDs), one per line,
             kept in a file OUTSIDE the repo.

Usage:
  python tools/leakcheck.py . --patterns-only
  python tools/leakcheck.py . --blocklist ~/private/blocklist.txt --history

Exit code 0 means clean, 1 means hits were found, 2 means the check could not run.
Hits are redacted by default so the output is safe to paste into logs. Use --show
on your own machine to see the matched text.

No dependencies beyond the Python standard library.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

PATTERNS = {
    "private_key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "api_key": (
        r"(?<![A-Za-z0-9])(?:sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{30,}|"
        r"github_pat_[A-Za-z0-9_]{30,}|xox[abprs]-[A-Za-z0-9-]{10,}|"
        r"AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,})"
    ),
    "telegram_token": r"(?<!\d)\d{8,10}:[A-Za-z0-9_-]{35}(?![A-Za-z0-9_-])",
    "email": r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
    "phone": r"(?<![\d.-])(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?![\d-])",
    "ein": r"(?<![\d-])\d{2}-\d{7}(?![\d-])",
    "ssn": r"(?<![\d-])\d{3}-\d{2}-\d{4}(?![\d-])",
    "internal_host": (
        r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.ts\.net\b|"
        r"(?<![A-Za-z0-9.-])(?=[A-Za-z0-9-]*[-\d])[A-Za-z0-9-]+\.(?:local|lan)\b"
    ),
    "private_ip": (
        r"(?<![\d.])(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|"
        r"172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|"
        r"100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3})(?![\d.])"
    ),
    "home_path": r"(?:/Users/|/home/|[A-Za-z]:\\Users\\)([A-Za-z0-9._-]+)",
}
COMPILED = {k: re.compile(v) for k, v in PATTERNS.items()}

# Forms that are safe by construction (see docs/PACK_SPEC.md, fixtures).
SAFE_EMAIL = re.compile(
    r"@(?:[A-Za-z0-9-]+\.)*(?:example\.(?:com|org|net)|[A-Za-z0-9-]+\.(?:invalid|test|example)|"
    r"users\.noreply\.github\.com)$",
    re.I,
)
SAFE_PHONE = re.compile(r"555[ .-]01\d{2}$")
SAFE_HOME_USERS = {"you", "yourname", "user", "username", "example", "runner", "me"}

BINARY_EXT = {
    ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".mp4", ".mov",
    ".xlsx", ".xls", ".docx", ".doc", ".pptx", ".zip", ".gz", ".tar", ".7z",
    ".db", ".sqlite", ".sqlite3", ".duckdb", ".parquet", ".pkl", ".bin",
}

MIN_TERM = 4


class Hit:
    __slots__ = ("where", "line", "kind", "text")

    def __init__(self, where: str, line: int, kind: str, text: str):
        self.where, self.line, self.kind, self.text = where, line, kind, text

    def render(self, show: bool) -> str:
        loc = f"{self.where}:{self.line}" if self.line else self.where
        if show:
            return f"{loc}  [{self.kind}]  {self.text}"
        digest = hashlib.sha1(self.text.lower().encode()).hexdigest()[:8]
        return f"{loc}  [{self.kind}]  <redacted #{digest}>"


def norm(s: str) -> str:
    """Lowercase, and turn every run of non-alphanumerics into one space."""
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


class Blocklist:
    """Matches private terms regardless of case, punctuation, or spacing."""

    def __init__(self, terms: list[str]):
        words, digits = set(), set()
        self.skipped = 0
        for raw in terms:
            raw = raw.strip()
            if not raw or raw.startswith("#"):
                continue
            n = norm(raw)
            if len(n) < MIN_TERM:
                self.skipped += 1
                continue
            words.add(n)
            sq = squash(raw)
            if sq.isdigit() and len(sq) >= 7:
                digits.add(sq)  # catches an ID written with or without its dashes
        self.count = len(words)
        self._word_res = self._compile(sorted(words, key=len, reverse=True), spaced=True)
        self._digit_res = self._compile(sorted(digits, key=len, reverse=True), spaced=False)

    @staticmethod
    def _compile(terms: list[str], spaced: bool, chunk: int = 800) -> list[re.Pattern]:
        out = []
        for i in range(0, len(terms), chunk):
            body = "|".join(re.escape(t) for t in terms[i : i + chunk])
            if spaced:
                out.append(re.compile(rf"(?<![a-z0-9])(?:{body})(?![a-z0-9])"))
            else:
                out.append(re.compile(rf"(?<!\d)(?:{body})(?!\d)"))
        return out

    def find(self, line: str) -> list[str]:
        found = []
        n = norm(line)
        if n:
            for rx in self._word_res:
                found += [m.group(0) for m in rx.finditer(n)]
        if self._digit_res:
            d = re.sub(r"[^0-9a-z]+", "", line.lower())
            for rx in self._digit_res:
                found += [m.group(0) for m in rx.finditer(d)]
        return found


def pattern_hits(line: str) -> list[tuple[str, str]]:
    out = []
    for kind, rx in COMPILED.items():
        for m in rx.finditer(line):
            text = m.group(0)
            if kind == "email" and SAFE_EMAIL.search(text):
                continue
            if kind == "phone" and SAFE_PHONE.search(text):
                continue
            if kind == "ein" and text.startswith("00-"):
                continue
            if kind == "ssn" and text.startswith("000-"):
                continue
            if kind == "home_path" and m.group(1).lower() in SAFE_HOME_USERS:
                continue
            out.append((kind, text))
    return out


def load_allow(repo: Path) -> tuple[set[str], set[str]]:
    """.leakcheck-allow: one entry per line. 'path:<file>' allows a binary file;
    anything else is a literal match to ignore (case-insensitive)."""
    literals, paths = set(), set()
    f = repo / ".leakcheck-allow"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("path:"):
                paths.add(line[5:].strip())
            else:
                literals.add(line.lower())
    return literals, paths


def list_files(repo: Path) -> list[Path]:
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), "ls-files", "-co", "--exclude-standard", "-z"],
            capture_output=True, check=True,
        ).stdout.decode("utf-8", "replace")
        files = [repo / p for p in out.split("\0") if p]
        if files:
            return files
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass
    return [p for p in repo.rglob("*") if p.is_file() and ".git" not in p.parts]


def is_binary(path: Path) -> bool:
    if path.suffix.lower() in BINARY_EXT:
        return True
    try:
        with open(path, "rb") as fh:
            return b"\0" in fh.read(8192)
    except OSError:
        return True


def scan_line(where, lineno, line, bl, allow, hits):
    for kind, text in pattern_hits(line):
        if text.lower() not in allow:
            hits.append(Hit(where, lineno, kind, text))
    if bl:
        for term in bl.find(line):
            if term not in allow:
                hits.append(Hit(where, lineno, "blocklist", term))


def scan_tree(repo: Path, bl, allow, allow_paths, hits):
    for path in list_files(repo):
        if not path.is_file():
            continue
        rel = path.relative_to(repo).as_posix()
        if rel == ".leakcheck-allow":
            continue
        scan_line(rel, 0, rel, bl, allow, hits)  # the file name itself
        if is_binary(path):
            if rel not in allow_paths:
                hits.append(Hit(rel, 0, "binary_file", rel))
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                for i, line in enumerate(fh, 1):
                    scan_line(rel, i, line, bl, allow, hits)
        except OSError as e:
            hits.append(Hit(rel, 0, "unreadable", str(e)))


def scan_history(repo: Path, bl, allow, hits):
    """Scan every commit message and every line ever added, on all refs."""
    try:
        proc = subprocess.Popen(
            ["git", "-C", str(repo), "log", "--all", "-p", "--no-color", "--no-ext-diff", "-U0"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        raise SystemExit("leakcheck: git not found; cannot scan history")
    commit = "?"
    assert proc.stdout is not None
    for raw in proc.stdout:
        line = raw.decode("utf-8", "replace")
        if line.startswith("commit "):
            commit = line.split()[1][:10]
            continue
        if line.startswith(("Author:", "Date:", "index ", "@@", "---", "diff --git")):
            if line.startswith("Author:"):
                # author emails are metadata the owner chose; still check the blocklist
                if bl:
                    for term in bl.find(line):
                        hits.append(Hit(f"history@{commit}", 0, "blocklist", term))
            continue
        if line.startswith("-") and not line.startswith("---"):
            body = line[1:]  # removed lines still exist in history
        elif line.startswith("+++"):
            body = line[4:]
        elif line.startswith("+"):
            body = line[1:]
        else:
            body = line  # commit message text
        scan_line(f"history@{commit}", 0, body, bl, allow, hits)
    proc.wait()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Fail if private terms or secrets appear in a repo.")
    ap.add_argument("repo", nargs="?", default=".")
    ap.add_argument("--blocklist", help="file of private terms, one per line, kept outside the repo")
    ap.add_argument("--patterns-only", action="store_true", help="run without a blocklist (for CI)")
    ap.add_argument("--history", action="store_true", help="also scan all git history")
    ap.add_argument("--show", action="store_true", help="print matched text (do not use in shared logs)")
    args = ap.parse_args(argv)

    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        print(f"leakcheck: {repo} is not a folder", file=sys.stderr)
        return 2

    bl = None
    if args.blocklist:
        bpath = Path(os.path.expanduser(args.blocklist)).resolve()
        if not bpath.is_file():
            print(f"leakcheck: blocklist not found: {bpath}", file=sys.stderr)
            return 2
        if repo == bpath or repo in bpath.parents:
            print("leakcheck: the blocklist is inside the repo. Move it out first.", file=sys.stderr)
            return 2
        bl = Blocklist(bpath.read_text(encoding="utf-8", errors="replace").splitlines())
        if bl.count == 0:
            print("leakcheck: the blocklist has no usable terms", file=sys.stderr)
            return 2
    elif not args.patterns_only:
        print("leakcheck: give --blocklist <file>, or --patterns-only to run without one", file=sys.stderr)
        return 2

    allow, allow_paths = load_allow(repo)
    hits: list[Hit] = []
    scan_tree(repo, bl, allow, allow_paths, hits)
    if args.history:
        scan_history(repo, bl, allow, hits)

    seen, unique = set(), []
    for h in hits:
        key = (h.where, h.line, h.kind, h.text.lower())
        if key not in seen:
            seen.add(key)
            unique.append(h)

    for h in unique:
        print(h.render(args.show))
    mode = f"{bl.count} blocklist terms + patterns" if bl else "patterns only"
    scope = "files + history" if args.history else "files"
    if bl and bl.skipped:
        print(f"note: skipped {bl.skipped} blocklist terms shorter than {MIN_TERM} characters")
    if unique:
        print(f"\nFAIL: {len(unique)} hit(s). Checked {scope}, {mode}.")
        return 1
    print(f"PASS: no hits. Checked {scope}, {mode}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

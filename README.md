# FraudWatch Starter

A free, beginner-friendly starter kit that lets your own AI helper check public government records for unusual patterns.

Built so a high school student or retiree can get started in about 10 minutes — **no coding, no terminal commands, and a safe practice round on fake data comes first.**

## Brand New? Start Here in 3 Easy Steps (No Coding Required)

### Option 1: Easiest — no GitHub account needed

1. Open an AI helper that can work with files on your computer (Claude Code, Cursor, Codex, Antigravity, or Gemini).
2. Paste this one sentence:

```
Download https://github.com/cheesygrin/fraudwatch-starter and follow START_HERE.md and AGENTS.md to set it up for me. Explain everything in plain English.
```

3. Answer a few friendly questions (what topic, which state, and how much time you have each week). Your helper handles the rest.

### Option 2: Private copy on GitHub

1. Click the green **Use this template** button at the top of this page → **Create a new repository**.
2. Set visibility to **Private** (do **not** click Fork — forks of public repos stay public forever).
3. Open your AI helper inside that folder and paste:

```
Follow START_HERE.md and AGENTS.md to set this up for me. Explain everything in plain English.
```

### Option 3: Clickable form first

Click **Code → Download ZIP**, unzip the folder, and double-click **`wizard/index.html`**. It runs completely offline with zero internet calls and walks you through one plain question at a time.

---

**Status: pre-release.** The engine (`engine/fw`), `demo` practice pack, three nationwide public-API starter packs (`grants-usaspending`, `biomed-nih`, `nonprofits-990`), offline setup wizard (`wizard/index.html`), local HTML packet viewer (`fw review html`), and safety checks are built and tested. See [docs/BLUEPRINT.md](docs/BLUEPRINT.md).

## What it does (in plain English)

1. **Pulls public records** into a private folder on your computer.
2. **Groups matching records** so spelling differences refer to the same organization.
3. **Flags unusual numbers** using simple, checkable math (no AI guessing).
4. **Tries to disprove each flag** using your AI model to look for ordinary, innocent explanations first.
5. **Writes a short report** with clickable official links, innocent explanations considered, and what is still unknown.
6. **Stops for a human** — you read the report in a clean local page and decide what (if anything) to do next.

## Built-in packs (free public data, no API keys needed)

- **`demo`**: made-up grants data for practicing completely offline.
- **`grants-usaspending`**: federal grants and contracts via USAspending.gov (all 50 states).
- **`biomed-nih`**: cancer and biomedical research grants via NIH RePORTER (all 50 states).
- **`nonprofits-990`**: charities and foundations via IRS Form 990 / ProPublica Nonprofit Explorer (all 50 states).

Want to check a different industry? Your AI helper can build a custom pack from your answers. See [docs/PACK_SPEC.md](docs/PACK_SPEC.md).

## What it will never do

- **It never sends, emails, or files anything.** There is no auto-submit code in this project. Filing is always a careful human choice, one report at a time.
- **It never calls anyone guilty.** A flag is only a reason to look closer at official public records.
- **It never profiles people.** Checks look only at numbers, filings, dates, and public records.

Read [docs/GROUND_RULES.md](docs/GROUND_RULES.md) before you begin.

## Keeping your work private

When you run this on real public records, your local `data/` and `packets/` folders contain names of real organizations that have not been found to have done anything wrong. Those folders stay private on your computer. Before ever publishing a copy or sharing a new pack, run:

```
python tools/build_blocklist.py /path/to/your/private/data --out ~/private/blocklist.txt
python tools/leakcheck.py . --blocklist ~/private/blocklist.txt --history
```

See [docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md).

## License

MIT. See [LICENSE](LICENSE).

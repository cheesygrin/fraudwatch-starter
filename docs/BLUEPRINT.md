# Blueprint

What we are building, in what order, and how we know each piece is done.

## Design in one paragraph

A small engine runs six fixed stages. It knows nothing about any industry. Everything specific to an industry lives in a **pack**: which public data to pull, how to link records, which red flags to compute, and where a human could report a lead. A **wizard** asks a newcomer a few questions and writes the config that ties engine, pack, and model together. The engine stops at a packet on disk. It never sends anything.

## Repo layout

```
engine/            the six stages and the CLI (fw)
packs/
  _template/       copy this to start a new pack
  demo/            invented data; what newcomers run first
  federal-programs/   Pack 1: spending in public programs
  park-records/       Pack 2: mobile home park buyouts
wizard/
  index.html       offline setup form, one file, no network calls
  questions.yaml   the question tree the form is built from
  WIZARD.md        same questions as a prompt for an AI assistant
tools/
  leakcheck.py     blocks private terms and secrets from being published
  build_blocklist.py
docs/
tests/
```

## The six stages

| Stage | Input | Output | Uses AI |
|---|---|---|---|
| ingest | pack source definitions | raw tables in a local database | no |
| resolve | raw tables | `entity` and `entity_link` tables | no |
| screen | entities and raw tables | `flag` rows, each pointing at the evidence rows | no |
| challenge | entities with enough flags | `survived` or `explained`, with reasons | yes |
| packet | survivors | one Markdown packet per lead in `packets/unreviewed/` | yes, for wording only |
| review | packets | packets moved to `reviewed/` or `dismissed/` by a person | no |

Rules the engine enforces regardless of pack:

- A lead needs flags from at least `min_flags` different screens (default 2) to reach **challenge**.
- **packet** stops when the weekly cap is reached. Remaining survivors wait in the queue.
- Every number in a packet carries its source table, row key, source URL, and retrieval date.
- The model sees evidence rows only. It is told to argue for the innocent explanation first.
- The model is reached through an OpenAI-compatible chat endpoint, so local servers and hosted APIs both work with a URL and a model name. A setup can list several endpoints, one per machine.
- Speed settings come from measurement (`fw tune`), never from guesses. See ENGINE_SPEC, "Hardware check and tuning".
- Storage is one local SQLite file. No services to install.

## Why screens are code, not AI

A model asked "is this fraud?" will give a confident answer either way. A SQL query that says "this provider billed more than any other in the state per patient, by a factor of nine" is checkable by anyone. So detection is deterministic math, and the model's job is to attack the result. That keeps the system honest and makes it cheap to run on small hardware.

## Build phases

Each phase ends with a check that must pass before the next one starts.

### Phase 0: foundation (done)

Repo, ground rules, pack format, wizard question tree, leak check with tests.

### Phase 1: engine on synthetic data (done)

Contract: [ENGINE_SPEC.md](ENGINE_SPEC.md). Gate: `tests/test_engine.py`.

- CLI: `fw ingest | resolve | screen | challenge | packet | review | run | status | doctor | tune | packs`.
- `packs/demo/`: an invented grants program with three planted cases and several honest outliers.
- `fw doctor --discover` reads the machine (memory, graphics cards, disk, configured endpoints) and probes common localhost ports for running model servers. `fw tune` measures each endpoint and picks the fastest settings that produced no errors. The engine spreads work across every healthy machine, retries, and resumes where it stopped.
- `fw review html` builds a self-contained zero-network local packet viewer at `packets/review.html`.
- **Done:** all 28 tests in `tests/test_engine.py` pass with zero skips.

### Starter packs (built fresh on public APIs, done)

- `packs/grants-usaspending/` — federal grants and contracts via USAspending.gov API (all 50 states, no key).
- `packs/biomed-nih/` — cancer and biomedical research grants via NIH RePORTER API (all 50 states, no key).
- `packs/nonprofits-990/` — charities and foundations via ProPublica Nonprofit Explorer / IRS Form 990 API (all 50 states, no key).
- **Done:** all three run cleanly offline against synthetic fixtures via `tests/test_packs.py`.

### Phase 4: wizard (done)

- `wizard/index.html` built from `questions.yaml`. Works from a double-click with networking off.
- Outputs `fraudwatch.config.yaml`, a personalized `SETUP.md`, and for industries with no pack, `PACK_BUILD_PROMPT.md`.
- Multi-agent pointer files (`CLAUDE.md`, `GEMINI.md`, `.github/copilot-instructions.md`) direct every coding assistant to `AGENTS.md`.

### Phase 5: release gate

- Everything in [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md), run by someone who did not do the port.
- Repo flips to public only after that.

## Out of scope, on purpose

- Submitting, emailing, or posting findings.
- Browser automation against government forms.
- Dashboards that display names of flagged organizations on a network.
- Scrapers for sites that prohibit scraping. Packs use bulk downloads, official APIs, and records requests.

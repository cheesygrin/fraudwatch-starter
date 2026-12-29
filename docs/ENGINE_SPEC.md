# Engine spec

The contract for `engine/`. Tests in `tests/test_engine.py` check it from the outside. If the spec and a test disagree, the test wins and the spec gets fixed.

## Ground

- Python 3.10 or newer. One dependency: PyYAML. Nothing else.
- Package `fw` lives in `engine/fw/`. `pyproject.toml` at the repo root installs it with a console command `fw` (`fw = "fw.cli:main"`). `python -m fw` must work with `PYTHONPATH=engine`.
- No imports of `smtplib`, `selenium`, `playwright`, `webbrowser`, or `pyautogui` anywhere in `engine/`. The engine makes network requests in exactly two places: source downloads in `ingest`, and chat requests to the model endpoints in the user's config.
- All state lives under the home folder: `$FW_HOME` if set, else the current folder. The engine creates `data/` and `packets/` there. Packs are read from `$FW_PACKS_DIR` if set, else `packs/` next to `engine/`.
- Every stage is safe to run twice. Running a stage again does not duplicate rows or packets.

## Commands

```
fw ingest   --pack NAME [--offline]
fw resolve  --pack NAME
fw screen   --pack NAME
fw challenge --pack NAME [--offline]
fw packet   --pack NAME [--weekly-cap N]
fw run      --pack NAME [--offline] [--weekly-cap N]     # all five in order
fw review   list | keep ID | dismiss ID
fw status
fw doctor   [--json]
fw tune     [--offline]
```

Exit code 0 on success, 1 on a failed stage, 2 on bad usage. Errors are one plain sentence on stderr that says what to do next.

`--offline` means: no network at all. `ingest` reads `packs/NAME/fixtures/<table>.csv`. `challenge` uses the built-in stub (below).

## Database

One SQLite file at `data/fraudwatch.db`.

```sql
CREATE TABLE source_run (source TEXT, table_name TEXT, fetched_at TEXT, url TEXT, rows INTEGER, sha256 TEXT);
-- one raw table per source, named by the source's `table:` (raw_awards, ...), with the
-- source's columns plus:  _row_id INTEGER PRIMARY KEY, _fetched_at TEXT, entity_id INTEGER
CREATE TABLE entity (entity_id INTEGER PRIMARY KEY, name TEXT, name_norm TEXT, address_norm TEXT);
CREATE TABLE entity_link (entity_id INTEGER, source_table TEXT, row_id INTEGER, method TEXT,
                          UNIQUE (source_table, row_id));
CREATE TABLE flag (flag_id INTEGER PRIMARY KEY, entity_id INTEGER, screen TEXT, severity INTEGER,
                   value REAL, evidence_table TEXT, evidence_key TEXT, says TEXT, innocent TEXT,
                   UNIQUE (entity_id, screen, evidence_table, evidence_key));
CREATE TABLE lead (entity_id INTEGER PRIMARY KEY, n_screens INTEGER, max_severity INTEGER,
                   status TEXT, challenge_json TEXT, updated_at TEXT);
CREATE TABLE packet (packet_id INTEGER PRIMARY KEY, entity_id INTEGER UNIQUE, path TEXT,
                     week TEXT, created_at TEXT);
```

`lead.status` moves one way: `queued` → `explained` or `survived` → `packeted` → `reviewed` or `dismissed`.

## Stages

**ingest.** For each source in the pack: load rows into its raw table, replacing earlier rows from the same source, and write one `source_run` row. Online kinds (`bulk_download`, `api`) fetch from the source URL with the pack's geography settings filled in. `file_drop` reads `data/drop/<table>.csv`.

**resolve.** Build entities from every raw row that has a `resolve:` mapping.

- `name_norm`: lowercase, punctuation removed, spaces collapsed, trailing legal suffix dropped (`llc`, `l l c`, `inc`, `incorporated`, `corp`, `corporation`, `co`, `company`, `ltd`, `lp`, `llp`).
- `address_norm`: lowercase, punctuation removed, spaces collapsed, common words shortened (`street`→`st`, `avenue`→`ave`, `suite`→`ste`, `boulevard`→`blvd`, `road`→`rd`, `drive`→`dr`).
- Two rows are the same entity when they share an ID named in `resolve.ids`, **or** when both `name_norm` and `address_norm` match. Same name alone is not enough. Same address alone is not enough.
- Write `entity`, `entity_link`, and set `entity_id` on each raw row. `entity.name` is the longest original spelling.

**screen.** Run each screen in the pack. Read its header comment (`screen`, `severity`, `says`, `innocent`, `params`), bind params, run the query, insert `flag` rows. Refuse to run (exit 1, name the screen) if the header lacks `says` or `innocent`, or if the SQL mentions any word in the pack's `forbidden_inputs`. Then rebuild `lead` for every entity with at least one flag: `n_screens` is the number of different screens. New leads with `n_screens >= min_flags` get status `queued`. Entities below `min_flags` get no lead row.

**challenge.** For each `queued` lead, build the evidence (its flags plus the rows they point to, at most `context_rows` rows) and ask the model using the pack's `prompts/challenge.md`. Parse `verdict:`. Store the full reply in `challenge_json`. Status becomes `explained` or `survived`. A reply that cannot be parsed after 3 tries leaves the lead `queued`.

Stub (used by `--offline`, no model needed): `survived` when the lead has flags from at least `min_flags` screens, and for each flag it returns the screen's own `innocent` text as the explanation it considered.

**packet.** For each `survived` lead, most screens first then highest severity, write `packets/unreviewed/<entity_id>-<slug>.md` and a `packet` row, status `packeted`. Stop when the number of packets created in the current ISO week reaches the weekly cap (`--weekly-cap`, else config `weekly_cap`, else 10). Leads over the cap stay `survived` for a later run.

A packet contains, in this order: a title with the organization name; a line saying this is a lead for human review and not a finding of wrongdoing; **What the records show** (one bullet per flag: the `says` sentence with the value filled in, the evidence table and key, source URL and retrieval time from `source_run`); **Innocent explanations considered** (per flag); **What is not known**; **What would settle it**; and the review checklist copied word for word from `docs/GROUND_RULES.md`. A packet never uses the words fraud, fraudster, guilty, criminal, scam, or illegal about the subject.

**review.** `list` prints each unreviewed packet's `packet_id`, organization name, and file path. `ID` is the `packet_id`. `keep ID` moves the file to `packets/reviewed/` and sets `reviewed`. `dismiss ID` moves it to `packets/dismissed/` and sets `dismissed`. Nothing else happens. No command sends a packet anywhere.

## Config

`fraudwatch.config.yaml` in the home folder. Everything has a default so `--offline` runs with no config file.

```yaml
pack: demo
geography: {state: FL}
weekly_cap: 10
endpoints:                     # one entry per machine or service that runs a model
  - name: main
    base_url: http://127.0.0.1:8080/v1
    model: local-model
    api_key_env: ""            # name of an environment variable; the key itself is never in this file
```

## Hardware check and tuning

People run this on very different machines, often more than one. The engine measures and tunes itself. It does not guess.

**`fw doctor`** looks at the machine and the configured endpoints and reports:

- operating system, CPU cores, memory, free disk in the home folder;
- graphics cards and their memory (NVIDIA through `nvidia-smi`, Apple Silicon as unified memory, none if neither);
- for each endpoint: reachable or not, response time, models it lists;
- a size class of model the machine can hold comfortably, from available memory: under 8 GB → use a hosted API or a very small model; 8–16 GB → small; 16–32 GB → medium; 32–64 GB → large; over 64 GB → very large. Size classes only. No model names, because those go stale.

It writes `data/hardware.json` and prints a plain-English summary. `--json` prints the JSON only, with keys `os`, `cpu_cores`, `ram_gb`, `gpus` (list), `disk_free_gb`, `endpoints` (list), `size_class`. It makes no network request except to the configured endpoints.

**`fw tune`** finds the fastest settings that are also reliable, by measurement:

1. For each reachable endpoint, send the same short challenge-style prompt at 1, 2, 4, then 8 requests at once.
2. Record tokens per second, slowest response, and errors at each level.
3. Stop climbing at the first level with any error or with less than 10 percent more total throughput than the level before.
4. Choose the highest level before that. Set `timeout_s` to three times the slowest response at that level, never under 60.
5. Write `data/tuning.json`: per endpoint `parallel`, `timeout_s`, `tokens_per_s`, and `measured_at`. Print what was chosen and why in two or three plain sentences.

`fw tune --offline` runs the same steps against a built-in fake endpoint, so the logic is testable without a model.

**How `challenge` uses it.** Work is spread across all healthy endpoints, each at its tuned `parallel`. Before each batch an endpoint must pass a quick health check. One that fails is skipped and its leads go to the others. A failed request is retried up to 3 times with growing waits. If no endpoint is healthy, leads stay `queued` and the command says so. No work is lost, and running again picks up where it stopped. With no `tuning.json`, every endpoint runs at `parallel: 1`.

**What an AI assistant may change.** An assistant setting this up runs `fw doctor` and `fw tune`, explains the results, and runs `fw tune` again after any hardware or model change. It may lower `parallel` for stability. It never sets `parallel` above what `fw tune` measured as error-free.

## The demo pack

`packs/demo/` is a complete pack on invented data: a made-up grants program. It is what `fw run --pack demo --offline` uses and what newcomers see first.

- Sources `awards` (table `raw_awards`: `award_id, recipient_name, recipient_address, program, amount, award_date`) and `registry` (table `raw_registry`: `doc_number, name, status, filed_date, dissolved_date, principal_address`).
- Screens: `formed_before_award` (registered under 30 days before first award), `paid_after_dissolved` (award dated after dissolution), `address_cluster` (4 or more different entities with awards at one address), `amount_outlier` (entity's award total over 5 times its program's median entity total).
- Between 35 and 60 organizations, all invented, in the safe forms listed in `docs/PACK_SPEC.md`.
- **Three planted cases**, each tripping at least two screens: `Zzyx Demo Health LLC`, `Qwxz Demo Supply Inc`, `Vexmoor Demo Services LLC`.
- **Honest outliers**, each tripping exactly one screen and never reaching a packet: `Quorvale Demo Holdings LLC` (a new subsidiary, formed days before its award), `Brelt Demo Logistics Inc` (one very large legitimate award total), and six unrelated organizations sharing `100 Example St Suite 200` (an office building).
- `Zzyx Demo Health LLC` appears in `awards` as `ZZYX DEMO HEALTH, L.L.C.` at the same address, to prove name matching.

`packs/_template/` stays empty for people to copy.

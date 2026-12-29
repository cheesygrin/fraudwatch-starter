# Pack spec

A pack is a folder that teaches the engine one industry. If you know a field well, you can write a pack without touching the engine.

```
packs/<pack-name>/
  pack.yaml          what this pack is and its settings
  sources/*.yaml     one file per public dataset
  screens/*.sql      one file per red flag (or .py for math SQL cannot do)
  prompts/challenge.md   how the model should attack a lead in this field
  reporting.md       who handles this kind of matter, for the human reviewer
  fixtures/          synthetic data only, used by tests and the demo
  README.md
```

## pack.yaml

```yaml
name: federal-programs
version: 0.1.0
summary: Spending anomalies in public programs.
subject: organization          # what a lead is about; see Ground Rules 4
geography:
  level: state                 # national | state | county
  required: [state]            # settings the user must supply
  optional: [counties]
settings:
  min_flags: 2                 # screens that must agree before challenge
  lookback_years: 5
sources: [awards, registry, exclusions]
screens: [address_cluster, formed_before_award, paid_after_dissolved]
forbidden_inputs:              # engine refuses screens that read these
  - nationality
  - ethnicity
  - religion
  - surname_origin
```

## sources/<name>.yaml

```yaml
name: registry
description: State corporate registry bulk file.
kind: bulk_download            # bulk_download | api | file_drop
url_template: "https://example.gov/{state}/corporations.csv"
terms_url: "https://example.gov/terms"
refresh: monthly
table: raw_registry
key: [document_number]
columns:
  document_number: text
  name: text
  status: text
  filed_date: date
  principal_address: text
resolve:                       # how this source joins the entity graph
  entity_name: name
  address: principal_address
  ids: {state_doc: document_number}
```

`file_drop` means the user downloads a file by hand and puts it in `data/drop/`. Use it when a source has no stable URL or requires a records request. A source must list its `terms_url`. Sources whose terms prohibit automated access must be `file_drop`.

## screens/<name>.sql

A screen is a query that returns one row per flagged entity. A header comment gives the plain-English meaning, because that text goes into the packet.

```sql
-- screen: formed_before_award
-- severity: 2
-- says: The organization was registered less than {days} days before it received its first award.
-- innocent: New subsidiaries of established companies often win awards quickly.
-- params: days=30
SELECT e.entity_id,
       a.award_id        AS evidence_key,
       'raw_awards'      AS evidence_table,
       julianday(a.award_date) - julianday(r.filed_date) AS value
FROM entity e
JOIN raw_registry r ON r.entity_id = e.entity_id
JOIN raw_awards   a ON a.entity_id = e.entity_id
WHERE julianday(a.award_date) - julianday(r.filed_date) BETWEEN 0 AND :days;
```

Required columns: `entity_id`, `evidence_table`, `evidence_key`, `value`. Required header fields: `screen`, `severity` (1 to 3), `says`, `innocent`.

The `innocent` line matters. Every screen must name the most common honest reason for the pattern. If you cannot think of one, the screen is probably too loose.

## prompts/challenge.md

Instructions for the model's red-team pass in this field. It must tell the model to:

1. Use only the evidence rows provided.
2. Try to explain every flag innocently first.
3. Answer `explained` or `survived`, with one sentence per flag.
4. List what additional public record would settle the question.

## reporting.md

Plain guidance for the human reviewer: which kinds of authority handle this kind of matter and what they expect. Link to official pages. No forms, no automation, no templates addressed to an agency.

## fixtures/

Invented data that exercises every screen: at least one planted case per screen and at least one honest outlier that a careless screen would flag. Use obviously fake values:

- Organization names that could not be real ("Zzyx Demo Health LLC").
- EINs starting `00-`, phone numbers in the `555-01xx` range, emails at `example.com`.
- Addresses on "Example St" or "Demo Ave".

`tools/leakcheck.py` treats those forms as safe and fails on anything that looks real.

## Acceptance for a new pack

- `fw run --pack <name> --offline` passes on its own fixtures.
- Every planted case is found. No honest outlier reaches a packet.
- Every source has a `terms_url`.
- `leakcheck` passes.
- No screen reads a column listed in `forbidden_inputs`.

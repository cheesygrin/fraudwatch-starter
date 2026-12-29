# Federal Grants & Contracts (`grants-usaspending`)

Screens federal grant and contract awards using the official public [USAspending.gov API](https://api.usaspending.gov/) (no API key required). Works for any US state configured in `fraudwatch.config.yaml`.

## Try it offline first

```
fw run --pack grants-usaspending --offline
```

## Notes for real runs

- Start with one state and review a small batch (`weekly_cap: 10`).
- Online API responses provide award-level summaries; verify street addresses and full award modifications directly on USAspending.gov before keeping a lead.

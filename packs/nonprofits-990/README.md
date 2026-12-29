# Nonprofits & Foundations (`nonprofits-990`)

Screens IRS Form 990 filings for charities, foundations, and tax-exempt organizations using the public [ProPublica Nonprofit Explorer API](https://projects.propublica.org/nonprofits/api) (no API key required). Works for any US state configured in `fraudwatch.config.yaml`.

## Try it offline first

```
fw run --pack nonprofits-990 --offline
```

## Notes for real runs

- Spend-down foundations and capital-campaign years legitimately report expenses above annual revenue. Always verify the full Form 990 PDF before keeping a lead.

# Cancer & Biomedical Research (`biomed-nih`)

Screens biomedical and cancer research awards using the official public [NIH RePORTER API](https://api.reporter.nih.gov/) (no API key required). Works for any US state configured in `fraudwatch.config.yaml` and pulls up to 250 awards per state query.

## Try it offline first

```
fw run --pack biomed-nih --offline
```

## Notes for real runs

- Large research universities legitimately hold many concurrent awards; always read the innocent explanations first.
- After checking grant anomalies, cross-check primary publications and trial records on [PubMed](https://pubmed.ncbi.nlm.nih.gov/), [PubPeer](https://pubpeer.com/), and [ClinicalTrials.gov](https://clinicaltrials.gov/) before keeping a lead.

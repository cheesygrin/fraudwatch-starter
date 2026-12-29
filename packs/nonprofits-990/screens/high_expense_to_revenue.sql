-- screen: high_expense_to_revenue
-- severity: 2
-- says: Reported expenses exceed {ratio_threshold} times annual revenue (ratio {value_rounded}x).
-- innocent: Foundations intentionally spending down reserves, disaster-relief years, or capital projects often spend more than one year's revenue.
-- params: ratio_threshold=1.5
SELECT entity_id,
       'raw_990_filings' AS evidence_table,
       ein AS evidence_key,
       CAST(total_expenses AS REAL) / CAST(total_revenue AS REAL) AS value
FROM raw_990_filings
WHERE entity_id IS NOT NULL
  AND total_revenue IS NOT NULL
  AND total_revenue > 0
  AND total_expenses IS NOT NULL
  AND (CAST(total_expenses AS REAL) / CAST(total_revenue AS REAL)) > :ratio_threshold;

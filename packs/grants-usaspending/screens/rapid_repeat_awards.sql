-- screen: rapid_repeat_awards
-- severity: 2
-- says: The organization received {value_rounded} distinct federal awards spanning 45 days or fewer (minimum {min_awards}).
-- innocent: Phased task orders, emergency disaster reimbursements, or multi-site renewals are often issued in batches inside the same quarter.
-- params: min_awards=3
WITH stats AS (
    SELECT entity_id,
           COUNT(DISTINCT award_id) AS n_awards,
           MIN(award_id) AS sample_award_id,
           julianday(MAX(start_date)) - julianday(MIN(start_date)) AS span_days
    FROM raw_federal_awards
    WHERE entity_id IS NOT NULL AND start_date IS NOT NULL AND start_date != ''
    GROUP BY entity_id
)
SELECT entity_id,
       'raw_federal_awards' AS evidence_table,
       sample_award_id AS evidence_key,
       n_awards AS value
FROM stats
WHERE n_awards >= :min_awards
  AND span_days <= 45;

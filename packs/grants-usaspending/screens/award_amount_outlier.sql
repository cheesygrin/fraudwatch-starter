-- screen: award_amount_outlier
-- severity: 2
-- says: Total federal awards for this organization exceed {multiplier} times the award-type median (ratio {value_rounded}x).
-- innocent: Major hospitals, universities, regional transit authorities, and sole-source suppliers routinely receive far above the median award.
-- params: multiplier=5
WITH totals AS (
    SELECT entity_id, award_type, SUM(amount) AS total_amount, MIN(award_id) AS sample_award_id
    FROM raw_federal_awards
    WHERE entity_id IS NOT NULL AND amount IS NOT NULL
    GROUP BY entity_id, award_type
),
ranked AS (
    SELECT award_type,
           total_amount,
           ROW_NUMBER() OVER (PARTITION BY award_type ORDER BY total_amount) AS rn,
           COUNT(*) OVER (PARTITION BY award_type) AS cnt
    FROM totals
),
medians AS (
    SELECT award_type, AVG(total_amount) AS median_amount
    FROM ranked
    WHERE rn IN ((cnt + 1) / 2, (cnt + 2) / 2)
    GROUP BY award_type
)
SELECT t.entity_id,
       'raw_federal_awards' AS evidence_table,
       t.sample_award_id AS evidence_key,
       t.total_amount / m.median_amount AS value
FROM totals t
JOIN medians m ON m.award_type = t.award_type
WHERE m.median_amount > 0
  AND t.total_amount > (:multiplier * m.median_amount);

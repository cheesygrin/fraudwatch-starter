-- screen: amount_outlier
-- severity: 2
-- says: Total program awards for this organization exceed {multiplier} times the program median (ratio {value_rounded}x).
-- innocent: Large logistics hubs, sole-source suppliers, or multi-site regional operators can legitimately receive far above the median award.
-- params: multiplier=5
WITH totals AS (
    SELECT entity_id, program, SUM(amount) AS total_amount, MIN(award_id) AS sample_award_id
    FROM raw_awards
    WHERE entity_id IS NOT NULL
    GROUP BY entity_id, program
),
ranked AS (
    SELECT program,
           total_amount,
           ROW_NUMBER() OVER (PARTITION BY program ORDER BY total_amount) AS rn,
           COUNT(*) OVER (PARTITION BY program) AS cnt
    FROM totals
),
medians AS (
    SELECT program, AVG(total_amount) AS median_amount
    FROM ranked
    WHERE rn IN ((cnt + 1) / 2, (cnt + 2) / 2)
    GROUP BY program
)
SELECT t.entity_id,
       'raw_awards' AS evidence_table,
       t.sample_award_id AS evidence_key,
       t.total_amount / m.median_amount AS value
FROM totals t
JOIN medians m ON m.program = t.program
WHERE m.median_amount > 0
  AND t.total_amount > (:multiplier * m.median_amount);

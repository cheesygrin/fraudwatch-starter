-- screen: revenue_peer_outlier
-- severity: 2
-- says: Reported revenue exceeds {multiplier} times the peer median for the same category code (ratio {value_rounded}x).
-- innocent: Large endowments, federated networks, hospital systems, or one-time capital campaigns legitimately dwarf peer median revenue.
-- params: multiplier=5
WITH grouped AS (
    SELECT entity_id,
           ein,
           COALESCE(NULLIF(ntee_code, ''), 'GENERAL') AS group_code,
           total_revenue
    FROM raw_990_filings
    WHERE entity_id IS NOT NULL AND total_revenue IS NOT NULL AND total_revenue > 0
),
ranked AS (
    SELECT group_code,
           total_revenue,
           ROW_NUMBER() OVER (PARTITION BY group_code ORDER BY total_revenue) AS rn,
           COUNT(*) OVER (PARTITION BY group_code) AS cnt
    FROM grouped
),
medians AS (
    SELECT group_code, AVG(total_revenue) AS median_rev
    FROM ranked
    WHERE rn IN ((cnt + 1) / 2, (cnt + 2) / 2)
    GROUP BY group_code
)
SELECT g.entity_id,
       'raw_990_filings' AS evidence_table,
       g.ein AS evidence_key,
       g.total_revenue / m.median_rev AS value
FROM grouped g
JOIN medians m ON m.group_code = g.group_code
WHERE m.median_rev > 0
  AND g.total_revenue > (:multiplier * m.median_rev);

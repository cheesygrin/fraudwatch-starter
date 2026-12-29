-- screen: award_size_outlier
-- severity: 2
-- says: Total NIH funding for this organization in one institute exceeds {multiplier} times the institute median (ratio {value_rounded}x).
-- innocent: Comprehensive cancer centers, academic hospitals, and multi-site clinical trial hubs routinely receive far above the median award total.
-- params: multiplier=5
WITH totals AS (
    SELECT entity_id, ic_code, SUM(award_amount) AS total_amount, MIN(project_num) AS sample_project
    FROM raw_nih_projects
    WHERE entity_id IS NOT NULL AND award_amount IS NOT NULL
    GROUP BY entity_id, ic_code
),
ranked AS (
    SELECT ic_code,
           total_amount,
           ROW_NUMBER() OVER (PARTITION BY ic_code ORDER BY total_amount) AS rn,
           COUNT(*) OVER (PARTITION BY ic_code) AS cnt
    FROM totals
),
medians AS (
    SELECT ic_code, AVG(total_amount) AS median_amount
    FROM ranked
    WHERE rn IN ((cnt + 1) / 2, (cnt + 2) / 2)
    GROUP BY ic_code
)
SELECT t.entity_id,
       'raw_nih_projects' AS evidence_table,
       t.sample_project AS evidence_key,
       t.total_amount / m.median_amount AS value
FROM totals t
JOIN medians m ON m.ic_code = t.ic_code
WHERE m.median_amount > 0
  AND t.total_amount > (:multiplier * m.median_amount);

-- screen: formed_before_award
-- severity: 2
-- says: The organization was registered less than {days} days before its earliest recorded award ({value_rounded} days).
-- innocent: New subsidiaries or project-specific entities created by established operators often win awards shortly after filing.
-- params: days=30
WITH first_award AS (
    SELECT entity_id, MIN(award_date) AS first_date, MIN(award_id) AS award_id
    FROM raw_awards
    WHERE entity_id IS NOT NULL
    GROUP BY entity_id
)
SELECT e.entity_id,
       'raw_awards' AS evidence_table,
       fa.award_id AS evidence_key,
       julianday(fa.first_date) - julianday(r.filed_date) AS value
FROM entity e
JOIN first_award fa ON fa.entity_id = e.entity_id
JOIN raw_registry r ON r.entity_id = e.entity_id
WHERE r.filed_date IS NOT NULL
  AND r.filed_date != ''
  AND julianday(fa.first_date) - julianday(r.filed_date) BETWEEN 0 AND :days;

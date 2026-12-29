-- screen: shared_facility_cluster
-- severity: 1
-- says: The organization shares its normalized location string with {value_rounded} award-holding research entities (threshold {min_entities}).
-- innocent: Biotech incubators, shared wet-lab buildings, and city-level location labels naturally group unrelated research teams.
-- params: min_entities=4
WITH org_entities AS (
    SELECT DISTINCT e.entity_id, e.address_norm
    FROM entity e
    JOIN raw_nih_projects p ON p.entity_id = e.entity_id
    WHERE e.address_norm IS NOT NULL AND e.address_norm != ''
),
clustered AS (
    SELECT address_norm, COUNT(DISTINCT entity_id) AS entity_count
    FROM org_entities
    GROUP BY address_norm
    HAVING COUNT(DISTINCT entity_id) >= :min_entities
)
SELECT oe.entity_id,
       'raw_nih_projects' AS evidence_table,
       MIN(p.project_num) AS evidence_key,
       c.entity_count AS value
FROM org_entities oe
JOIN clustered c ON c.address_norm = oe.address_norm
JOIN raw_nih_projects p ON p.entity_id = oe.entity_id
GROUP BY oe.entity_id, c.entity_count;

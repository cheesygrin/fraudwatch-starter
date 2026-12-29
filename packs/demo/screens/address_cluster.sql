-- screen: address_cluster
-- severity: 1
-- says: The organization shares its normalized address with {value_rounded} award-receiving entities (threshold {min_entities}).
-- innocent: Multi-tenant office buildings, incubators, coworking spaces, and registered-agent suites routinely house unrelated organizations.
-- params: min_entities=4
WITH award_entities AS (
    SELECT DISTINCT e.entity_id, e.address_norm
    FROM entity e
    JOIN raw_awards a ON a.entity_id = e.entity_id
    WHERE e.address_norm IS NOT NULL AND e.address_norm != ''
),
clustered AS (
    SELECT address_norm, COUNT(DISTINCT entity_id) AS entity_count
    FROM award_entities
    GROUP BY address_norm
    HAVING COUNT(DISTINCT entity_id) >= :min_entities
)
SELECT ae.entity_id,
       'raw_awards' AS evidence_table,
       MIN(a.award_id) AS evidence_key,
       c.entity_count AS value
FROM award_entities ae
JOIN clustered c ON c.address_norm = ae.address_norm
JOIN raw_awards a ON a.entity_id = ae.entity_id
GROUP BY ae.entity_id, c.entity_count;

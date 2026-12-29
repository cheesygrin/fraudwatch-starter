-- screen: high_project_concentration
-- severity: 2
-- says: The organization holds {value_rounded} distinct projects in the same institute and fiscal year (threshold {min_projects}).
-- innocent: Major teaching hospitals and multi-department research campuses routinely run many concurrent projects under one parent institution.
-- params: min_projects=4
SELECT entity_id,
       'raw_nih_projects' AS evidence_table,
       MIN(project_num) AS evidence_key,
       COUNT(DISTINCT project_num) AS value
FROM raw_nih_projects
WHERE entity_id IS NOT NULL
GROUP BY entity_id, ic_code, fiscal_year
HAVING COUNT(DISTINCT project_num) >= :min_projects;

-- screen: paid_after_dissolved
-- severity: 3
-- says: An award date falls {value_rounded} days after the organization's recorded dissolution date.
-- innocent: Closeout payments, delayed disbursements, or late registry reinstatement updates can follow a dissolution filing date.
SELECT a.entity_id,
       'raw_awards' AS evidence_table,
       a.award_id AS evidence_key,
       julianday(a.award_date) - julianday(r.dissolved_date) AS value
FROM raw_awards a
JOIN raw_registry r ON r.entity_id = a.entity_id
WHERE r.dissolved_date IS NOT NULL
  AND r.dissolved_date != ''
  AND a.award_date IS NOT NULL
  AND a.award_date != ''
  AND julianday(a.award_date) > julianday(r.dissolved_date);

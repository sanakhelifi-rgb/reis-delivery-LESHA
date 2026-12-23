-- Recertification frequencies that are not linked to any risk level. READ-ONLY.
--
-- REIS chooses the customers of a frequency by its linked risk levels. A frequency with no link is
-- listed like any other, but no customer ever becomes due for review, and nothing reports it.
--
-- Run it on any REIS 5.2 or 5.3 database:  psql "$DATABASE_URL" -f recertification-links.sql
-- No row returned = every enabled frequency has a risk level.
-- A row with client_segments > 0 may be intended: confirm it with the consultant.
SELECT f.name,
       f.client_type,
       f.periodic_recertification,
       f.periodic_recertification_unit,
       (SELECT count(*) FROM recertification_frequency_client_segments s
         WHERE s.recertification_frequency_id = f.id) AS client_segments
  FROM recertification_frequency f
 WHERE f.is_enabled IS NOT FALSE
   AND NOT EXISTS (SELECT 1 FROM recertification_frequency_risk_levels x
                    WHERE x.recertification_frequency_id = f.id)
 ORDER BY f.name;

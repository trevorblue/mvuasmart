-- Ngao fix 3 of 4: wire C2 and C3, which need no new science.
--
-- C2 "Rift Valley fever, human risk" and C3 "Aflatoxin food safety" are the only two
-- alerts in the blueprint that require no model and no new data. They carry a signal
-- Ngao already computes, to a different audience, with different wording and a different
-- action:
--
--   B3 -> C2   the same rvf_risk score. B3 tells a herder to vaccinate animals.
--              C2 tells a clinic to expect patients and a health promoter to warn
--              against raw milk and handling sick animals.
--   A3 -> C3   the same aflatoxin_risk score. A3 tells a farmer how to dry and store.
--              C3 tells a food safety officer and a miller where to sample and test.
--
-- Nothing here invents a number. Each C row points at the same score_id as its parent,
-- so if the parent score changes the health alert changes with it, and if the parent is
-- a replay or a demo row the health alert inherits that flag too. An alert that
-- duplicated the score would be able to drift away from it silently.
--
-- Safe to re-run.

-- 1. Record the parent relationship, so a C alert can never be read as independent
--    evidence of the same event.
DECLARE
  n NUMBER;
BEGIN
  SELECT COUNT(*) INTO n FROM user_tab_columns
   WHERE table_name = 'ALERTS' AND column_name = 'DERIVED_FROM_ALERT_ID';
  IF n = 0 THEN
    EXECUTE IMMEDIATE 'ALTER TABLE alerts ADD (derived_from_alert_id NUMBER)';
  END IF;
  SELECT COUNT(*) INTO n FROM user_constraints
   WHERE constraint_name = 'FK_ALERTS_DERIVED_FROM';
  IF n = 0 THEN
    EXECUTE IMMEDIATE 'ALTER TABLE alerts ADD CONSTRAINT fk_alerts_derived_from '
      || 'FOREIGN KEY (derived_from_alert_id) REFERENCES alerts(alert_id)';
  END IF;
END;
/

-- 2. Which parent each health alert follows, and who it goes to.
MERGE INTO alert_types t
USING (
  SELECT 'C2' alert_type, 'rvf_human'    hazard, 'B3' parent_alert_type FROM dual UNION ALL
  SELECT 'C3',            'aflatoxin_fs',        'A3'                   FROM dual
) s ON (t.alert_type = s.alert_type)
WHEN MATCHED THEN UPDATE SET t.hazard = s.hazard;

DECLARE
  n NUMBER;
BEGIN
  SELECT COUNT(*) INTO n FROM user_tab_columns
   WHERE table_name = 'ALERT_TYPES' AND column_name = 'PARENT_ALERT_TYPE';
  IF n = 0 THEN
    EXECUTE IMMEDIATE 'ALTER TABLE alert_types ADD (parent_alert_type VARCHAR2(4))';
  END IF;
END;
/

UPDATE alert_types SET parent_alert_type = 'B3' WHERE alert_type = 'C2';
UPDATE alert_types SET parent_alert_type = 'A3' WHERE alert_type = 'C3';

-- 3. Messages. Health teams get a different instruction from the same signal.
--    Swahili and English, inside one 160-character SMS segment.
MERGE INTO alert_template t
USING (
  SELECT 'rvf_human' hazard, 'warning' severity, 'sw' lang,
         'Ngao {ward}: hatari ya homa ya Bonde la Ufa kwa watu. Tahadharisha kliniki. Epuka maziwa mabichi na kuchinja mifugo mgonjwa. Uhakika {conf}%.' body FROM dual UNION ALL
  SELECT 'rvf_human','warning','en',
         'Ngao {ward}: human Rift Valley fever risk. Alert clinics. Avoid raw milk and slaughtering sick animals. Confidence {conf}%.' FROM dual UNION ALL
  SELECT 'rvf_human','watch','sw',
         'Ngao {ward}: angalia wagonjwa wa homa kali na kutokwa damu. Ripoti kwa afisa wa afya. Uhakika {conf}%.' FROM dual UNION ALL
  SELECT 'rvf_human','watch','en',
         'Ngao {ward}: watch for patients with high fever and bleeding. Report to the health officer. Confidence {conf}%.' FROM dual UNION ALL
  SELECT 'aflatoxin_fs','warning','sw',
         'Ngao {ward}: hatari ya sumu kuvu mahindi baada ya mvua. Pima mahindi sokoni na kwa wamiliki wa posho. Uhakika {conf}%.' FROM dual UNION ALL
  SELECT 'aflatoxin_fs','warning','en',
         'Ngao {ward}: aflatoxin risk in maize after a wet harvest. Sample and test at markets and mills. Confidence {conf}%.' FROM dual UNION ALL
  SELECT 'aflatoxin_fs','watch','sw',
         'Ngao {ward}: hali ya unyevu inaweza kuzalisha sumu kuvu. Panga upimaji wa sampuli. Uhakika {conf}%.' FROM dual UNION ALL
  SELECT 'aflatoxin_fs','watch','en',
         'Ngao {ward}: damp conditions could produce aflatoxin. Plan sample testing. Confidence {conf}%.' FROM dual
) s ON (t.hazard = s.hazard AND t.severity = s.severity AND t.lang = s.lang)
WHEN MATCHED THEN UPDATE SET t.body = s.body
WHEN NOT MATCHED THEN INSERT (hazard, severity, lang, body)
  VALUES (s.hazard, s.severity, s.lang, s.body);

-- 4. Derive the health alerts from their parents.
--    One row per parent alert that does not already have a child. The child shares the
--    parent's score_id, ward, severity, issued time, replay flag and demo flag.
INSERT INTO alerts (
  alert_id, alert_type, hazard, ward_id, score_id, severity, probability,
  issued_at, is_replay, is_demo, derived_from_alert_id
)
SELECT
  alerts_seq.NEXTVAL,
  c.alert_type,
  c.hazard,
  p.ward_id,
  p.score_id,
  p.severity,
  p.probability,
  p.issued_at,
  p.is_replay,
  p.is_demo,
  p.alert_id
FROM alerts p
JOIN alert_types c ON c.parent_alert_type = p.alert_type
WHERE c.alert_type IN ('C2', 'C3')
  AND NOT EXISTS (
    SELECT 1 FROM alerts x
     WHERE x.derived_from_alert_id = p.alert_id
       AND x.alert_type = c.alert_type
  );

COMMIT;

-- 5. What got wired, and proof that no C alert carries its own invented probability.
SELECT a.alert_type, COUNT(*) alerts,
       SUM(CASE WHEN a.derived_from_alert_id IS NULL THEN 1 ELSE 0 END) orphans,
       SUM(CASE WHEN a.is_demo = 'Y' THEN 1 ELSE 0 END) demo_rows
  FROM alerts a
 WHERE a.alert_type IN ('A3', 'B3', 'C2', 'C3')
 GROUP BY a.alert_type
 ORDER BY a.alert_type;

-- A C alert whose probability has drifted from its parent is a bug. This must return
-- zero rows.
SELECT c.alert_id, c.alert_type, c.probability child_p, p.probability parent_p
  FROM alerts c
  JOIN alerts p ON p.alert_id = c.derived_from_alert_id
 WHERE c.alert_type IN ('C2', 'C3')
   AND (c.probability <> p.probability OR c.score_id <> p.score_id);

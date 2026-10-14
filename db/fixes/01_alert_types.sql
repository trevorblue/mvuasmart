-- Ngao fix 1 of 4: alert codes, so they match the blueprint.
--
-- The demo load filed Rift Valley fever as B1. In the blueprint B1 is river flood and
-- B3 is Rift Valley fever. Codes appear on slides, in the vet priority list and in the
-- scorecard, so they have to agree with the document judges are given.
--
-- Safe to re-run. APEX pages filter on alert_types.hazard, which does not change here.

-- 1. Add the alert types the blueprint defines but the demo load never created.
MERGE INTO alert_types t
USING (
  SELECT 'B1' alert_type, 'HERD'   service, 'River flooding'                    name, 0.300 act_threshold, 0.100 watch_threshold, 24 cooldown_hours, 'Y' overrides_cap, 'herder,both,farmer'              audience_roles, 'river_flood' hazard FROM dual UNION ALL
  SELECT 'B2', 'HERD',   'Flash flooding',                      0.600, 0.350, 24, 'Y', 'herder,both,farmer',              'flash_flood'  FROM dual UNION ALL
  SELECT 'B3', 'HERD',   'Rift Valley fever risk',              0.600, 0.350, 72, 'Y', 'herder,both,health_promoter',     'rvf'          FROM dual UNION ALL
  SELECT 'B4', 'HERD',   'Drought and grazing',                 0.600, 0.350, 168,'N', 'herder,both,committee',           'drought'      FROM dual UNION ALL
  SELECT 'C1', 'HEALTH', 'Cholera risk after flooding',         0.600, 0.350, 72, 'Y', 'health_promoter',                 'cholera'      FROM dual UNION ALL
  SELECT 'C2', 'HEALTH', 'Rift Valley fever, human risk',       0.600, 0.350, 72, 'Y', 'health_promoter',                 'rvf_human'    FROM dual UNION ALL
  SELECT 'C3', 'HEALTH', 'Aflatoxin food safety',               0.600, 0.350, 168,'N', 'health_promoter',                 'aflatoxin_fs' FROM dual
) s ON (t.alert_type = s.alert_type)
WHEN NOT MATCHED THEN INSERT
  (alert_type, service, name, act_threshold, watch_threshold, cooldown_hours, overrides_cap, audience_roles, hazard)
  VALUES (s.alert_type, s.service, s.name, s.act_threshold, s.watch_threshold, s.cooldown_hours, s.overrides_cap, s.audience_roles, s.hazard);

-- 2. Move the existing Rift Valley fever rows from B1 to B3.
--    Order matters: alerts reference risk_scores, so scores move first.
UPDATE risk_scores SET alert_type = 'B3'
 WHERE alert_type = 'B1'
   AND score_id IN (SELECT score_id FROM risk_scores WHERE is_replay = 'Y')
   AND EXISTS (SELECT 1 FROM alert_types WHERE alert_type = 'B3');

UPDATE alerts SET alert_type = 'B3', hazard = 'rvf'
 WHERE alert_type = 'B1' AND hazard = 'rvf';

-- 3. Point B1 at what it actually means now.
UPDATE alert_types
   SET name = 'River flooding', hazard = 'river_flood',
       act_threshold = 0.300, watch_threshold = 0.100,
       audience_roles = 'herder,both,farmer'
 WHERE alert_type = 'B1';

-- 4. Templates for the new hazards, Swahili and English, inside one SMS segment.
MERGE INTO alert_template t
USING (
  SELECT 'rvf' hazard, 'warning' severity, 'sw' lang, 'Ngao {ward}: hatari ya homa ya Bonde la Ufa inaongezeka. Chanja mifugo sasa. Usinywe maziwa ya mnyama mgonjwa. Uhakika {conf}%.' body FROM dual UNION ALL
  SELECT 'rvf','warning','en','Ngao {ward}: Rift Valley fever risk is rising. Vaccinate your animals now. Do not drink milk from a sick animal. Confidence {conf}%.' FROM dual UNION ALL
  SELECT 'rvf','watch','sw','Ngao {ward}: dalili za homa ya Bonde la Ufa zinaanza. Angalia mifugo, ripoti mimba zilizoharibika. Uhakika {conf}%.' FROM dual UNION ALL
  SELECT 'rvf','watch','en','Ngao {ward}: early signs of Rift Valley fever. Watch your animals and report miscarriages. Confidence {conf}%.' FROM dual UNION ALL
  SELECT 'river_flood','warning','sw','Ngao {ward}: mto unatarajiwa kufurika. Hamisha mifugo na familia mbali na mto. Uhakika {conf}%.' FROM dual UNION ALL
  SELECT 'river_flood','warning','en','Ngao {ward}: the river is expected to flood. Move animals and family away from the river. Confidence {conf}%.' FROM dual UNION ALL
  SELECT 'flash_flood','warning','sw','Ngao {ward}: mafuriko ya ghafla yanatarajiwa. Epuka mikondo ya maji na maeneo ya chini. Uhakika {conf}%.' FROM dual UNION ALL
  SELECT 'flash_flood','warning','en','Ngao {ward}: flash flooding expected. Avoid stream crossings and low ground. Confidence {conf}%.' FROM dual
) s ON (t.hazard = s.hazard AND t.severity = s.severity AND t.lang = s.lang)
WHEN NOT MATCHED THEN INSERT (hazard, severity, lang, body)
  VALUES (s.hazard, s.severity, s.lang, s.body);

COMMIT;

SELECT alert_type, service, hazard, name FROM alert_types ORDER BY alert_type;

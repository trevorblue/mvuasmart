-- All twelve alert types and their SMS copy, Swahili and English.
--
-- Port of db/fixes/01_alert_types.sql. Oracle needed MERGE ... USING (SELECT ... FROM dual)
-- to get an idempotent insert; Postgres has ON CONFLICT, so this is the same logic in a
-- quarter of the lines.
--
-- Codes follow the blueprint, which matters because they appear on slides and in the
-- scorecard: B1 is river flooding and B3 is Rift Valley fever, not the other way round.
--
-- The thresholds are the ones each alert was validated at. A2 is 0.15 because that is the
-- operating point its 52% catch rate was measured at, and it is not a round number by
-- accident. B1 is 0.300 to ACT and 0.100 to WATCH, which is the GloFAS member-share rule
-- and the 70%-of-return-level watch that bought nine days instead of two.
--
-- Safe to re-run.

INSERT INTO alert_types
  (alert_type, service, name, hazard, act_threshold, watch_threshold,
   cooldown_hours, overrides_cap, audience_roles)
VALUES
  ('A1','FARM',  'Dry harvest window',            'dry_window',   0.600, 0.350, 48,  FALSE, 'farmer,both,coop'),
  ('A2','FARM',  'Heavy rain in 48 hours',        'heavy_rain',   0.150, 0.080, 24,  TRUE,  'farmer,both,coop'),
  ('A3','FARM',  'Aflatoxin risk',                'aflatoxin',    0.600, 0.350, 168, FALSE, 'farmer,both,coop'),
  ('A4','FARM',  'Field flooding',                'field_flood',  0.600, 0.350, 24,  TRUE,  'farmer,both'),
  ('A5','FARM',  'Dryer booking',                 'dryer',        0.600, 0.350, 48,  FALSE, 'farmer,both,operator'),
  ('B1','HERD',  'River flooding',                'river_flood',  0.300, 0.100, 24,  TRUE,  'herder,both,farmer'),
  ('B2','HERD',  'Flash flooding',                'flash_flood',  0.600, 0.350, 24,  TRUE,  'herder,both,farmer'),
  ('B3','HERD',  'Rift Valley fever risk',        'rvf',          0.600, 0.350, 72,  TRUE,  'herder,both,health_promoter'),
  ('B4','HERD',  'Drought and grazing',           'drought',      0.600, 0.350, 168, FALSE, 'herder,both,committee'),
  -- B4_OBS is what the vegetation looks like TODAY, measured, not forecast. It is a
  -- separate code from B4 on purpose: B4 is the 48-day forecast and carries a calibrated
  -- probability, while this carries VCI3M in raw_score and no probability at all, because
  -- an observation is not a prediction and has no uncertainty to calibrate.
  --
  -- The threshold is 35, which is NDMA's own published drought trigger, not ours. There
  -- is nothing for us to have validated here and nothing claimed: the honest description
  -- is that this reports a published index at its published threshold.
  ('B4_OBS','HERD','Drought now, observed',       'drought_now',  NULL,  NULL,  168, FALSE, 'herder,both,committee'),
  ('C1','HEALTH','Cholera risk after flooding',   'cholera',      0.600, 0.350, 72,  TRUE,  'health_promoter'),
  ('C2','HEALTH','Rift Valley fever, human risk', 'rvf_human',    0.600, 0.350, 72,  TRUE,  'health_promoter'),
  ('C3','HEALTH','Aflatoxin food safety',         'aflatoxin_fs', 0.600, 0.350, 168, FALSE, 'health_promoter')
ON CONFLICT (alert_type) DO UPDATE SET
  service         = EXCLUDED.service,
  name            = EXCLUDED.name,
  hazard          = EXCLUDED.hazard,
  act_threshold   = EXCLUDED.act_threshold,
  watch_threshold = EXCLUDED.watch_threshold,
  cooldown_hours  = EXCLUDED.cooldown_hours,
  overrides_cap   = EXCLUDED.overrides_cap,
  audience_roles  = EXCLUDED.audience_roles;

-- The SMS copy. Each body fits one 160-character GSM segment so one alert costs one SMS,
-- which is the whole unit economics. {ward} and {conf} are filled at send time; {conf} is
-- dropped entirely when confidence_pct is NULL rather than printed as a blank.
INSERT INTO alert_template (hazard, severity, lang, body) VALUES
  ('dry_window','watch','sw','Ngao {ward}: siku 3 kavu zinatarajiwa. Vuna na kausha mahindi sasa. Uhakika {conf}%.'),
  ('dry_window','watch','en','Ngao {ward}: 3 dry days expected. Harvest and dry your maize now. Confidence {conf}%.'),
  ('heavy_rain','warning','sw','Ngao {ward}: mvua kubwa saa 48 zijazo. Funika mahindi yanayokaushwa sasa. Uhakika {conf}%.'),
  ('heavy_rain','warning','en','Ngao {ward}: heavy rain within 48 hours. Cover the drying maize now. Confidence {conf}%.'),
  ('aflatoxin','warning','sw','Ngao {ward}: hatari ya aflatoxin. Kausha chini ya 13%, tumia magunia yanayofungwa, pima.'),
  ('aflatoxin','warning','en','Ngao {ward}: aflatoxin risk. Dry below 13%, use airtight bags, and test before selling.'),
  ('field_flood','warning','sw','Ngao {ward}: mashamba ya chini yanaweza kujaa maji. Vuna mashamba ya chini kwanza.'),
  ('field_flood','warning','en','Ngao {ward}: low fields may flood. Harvest your low-lying fields first.'),
  ('dryer','watch','sw','Ngao {ward}: kikaushio kinapatikana. Jibu 1 kuhifadhi nafasi ya magunia yako.'),
  ('dryer','watch','en','Ngao {ward}: a dryer is available near you. Reply 1 to book a slot for your bags.'),
  ('river_flood','warning','sw','Ngao {ward}: mto unatarajiwa kufurika. Hamisha mifugo na familia mbali na mto. Uhakika {conf}%.'),
  ('river_flood','warning','en','Ngao {ward}: the river is expected to flood. Move animals and family away from the river. Confidence {conf}%.'),
  ('river_flood','watch','sw','Ngao {ward}: mto unapanda. Anza kupanga kuhamisha mifugo kutoka eneo la mto.'),
  ('river_flood','watch','en','Ngao {ward}: the river is rising. Start planning to move animals off the flood plain.'),
  ('flash_flood','warning','sw','Ngao {ward}: mafuriko ya ghafla yanatarajiwa. Epuka mikondo ya maji na maeneo ya chini.'),
  ('flash_flood','warning','en','Ngao {ward}: flash flooding expected. Avoid stream crossings and low ground.'),
  ('rvf','warning','sw','Ngao {ward}: hatari ya homa ya Bonde la Ufa inaongezeka. Chanja mifugo sasa. Usinywe maziwa ya mnyama mgonjwa.'),
  ('rvf','warning','en','Ngao {ward}: Rift Valley fever risk is rising. Vaccinate your animals now. Do not drink milk from a sick animal.'),
  ('rvf','watch','sw','Ngao {ward}: hali ya hewa inafaa homa ya Bonde la Ufa. Angalia mifugo, ripoti mimba zilizoharibika.'),
  ('rvf','watch','en','Ngao {ward}: weather now favours Rift Valley fever. Watch your animals and report any abortions.'),
  ('drought','watch','sw','Ngao {ward}: ukame unatarajiwa wiki 7 zijazo. Tafuta malisho mengine au fikiria kuuza.'),
  ('drought','watch','en','Ngao {ward}: drought expected in about 7 weeks. Arrange other grazing or consider selling early.'),
  -- Present tense, because this one is measured and already happening.
  ('drought_now','watch','sw','Ngao {ward}: malisho yamepungua sasa kwa kipimo cha setilaiti. Punguza mifugo au tafuta malisho mengine.'),
  ('drought_now','watch','en','Ngao {ward}: grazing is already below the drought threshold by satellite. Reduce stock or find other grazing.'),
  ('cholera','warning','sw','Ngao {ward}: hatari ya kipindupindu baada ya mafuriko. Chemsha maji au tumia dawa ya maji.'),
  ('cholera','warning','en','Ngao {ward}: cholera conditions after flooding. Boil or treat all drinking water.'),
  ('rvf_human','warning','sw','Ngao {ward}: homa ya Bonde la Ufa kwa watu. Usichinje mnyama mgonjwa. Nenda kliniki ukiwa na homa.'),
  ('rvf_human','warning','en','Ngao {ward}: Rift Valley fever human risk. Do not slaughter sick animals. Go to a clinic if you have fever.'),
  ('aflatoxin_fs','warning','sw','Ngao {ward}: hatari ya aflatoxin katika chakula. Usitumie mahindi yaliyoharibika au yenye ukungu.'),
  ('aflatoxin_fs','warning','en','Ngao {ward}: aflatoxin food safety risk. Do not eat mouldy or discoloured maize.'),

  -- Every hazard needs BOTH severities, in BOTH languages. A missing pair does not raise
  -- an error: the drafting query simply joins to nothing and the alert is never written.
  -- That is exactly what happened on the first run of this port - 23 dry-window and 11
  -- drought wards at ACT drafted nothing at all, silently, because only the watch wording
  -- existed. The completeness check at the bottom of this file now fails loudly instead.
  ('dry_window','warning','sw','Ngao {ward}: dirisha kavu limefika. Vuna na kausha mahindi SASA kabla mvua irudi.'),
  ('dry_window','warning','en','Ngao {ward}: the dry window is here. Harvest and dry your maize NOW, before the rain returns.'),
  ('heavy_rain','watch','sw','Ngao {ward}: mvua inawezekana siku 2 zijazo. Kuwa tayari kufunika mahindi.'),
  ('heavy_rain','watch','en','Ngao {ward}: rain is possible in the next 2 days. Be ready to cover the maize.'),
  ('aflatoxin','watch','sw','Ngao {ward}: hali inaelekea kwa aflatoxin. Angalia unyevu wa mahindi kabla kuhifadhi.'),
  ('aflatoxin','watch','en','Ngao {ward}: conditions are trending towards aflatoxin. Check grain moisture before storing.'),
  ('field_flood','watch','sw','Ngao {ward}: mashamba ya chini yanaweza kujaa maji. Angalia mifereji ya maji.'),
  ('field_flood','watch','en','Ngao {ward}: low fields may take water. Check your drainage furrows.'),
  ('dryer','warning','sw','Ngao {ward}: mahindi yako yana hatari. Kikaushio kinapatikana leo. Jibu 1 kuhifadhi nafasi.'),
  ('dryer','warning','en','Ngao {ward}: your maize is at risk. A dryer is free today. Reply 1 to book a slot.'),
  ('flash_flood','watch','sw','Ngao {ward}: mvua kubwa inaweza kusababisha mafuriko ya ghafla. Epuka mikondo ya maji.'),
  ('flash_flood','watch','en','Ngao {ward}: heavy rain could cause flash flooding. Stay away from stream crossings.'),
  ('drought','warning','sw','Ngao {ward}: ukame unatarajiwa. Uza mifugo isiyo ya lazima sasa wakati bei ni nzuri.'),
  ('drought','warning','en','Ngao {ward}: drought is expected. Sell non-essential animals now, while prices still hold.'),
  ('drought_now','warning','sw','Ngao {ward}: malisho yamepungua sana sasa. Hamisha mifugo au uza baadhi haraka.'),
  ('drought_now','warning','en','Ngao {ward}: grazing is severely short right now. Move animals or sell some without delay.'),
  ('cholera','watch','sw','Ngao {ward}: maji yanaweza kuwa si safi baada ya mvua. Chemsha maji ya kunywa.'),
  ('cholera','watch','en','Ngao {ward}: water may be unsafe after the rain. Boil your drinking water.'),
  ('rvf_human','watch','sw','Ngao {ward}: hatari ya homa ya Bonde la Ufa inaongezeka. Epuka kuchinja mnyama mgonjwa.'),
  ('rvf_human','watch','en','Ngao {ward}: Rift Valley fever risk is rising. Avoid slaughtering any sick animal.'),
  ('aflatoxin_fs','watch','sw','Ngao {ward}: angalia mahindi kabla kula. Yenye ukungu yasitumike kwa watu au mifugo.'),
  ('aflatoxin_fs','watch','en','Ngao {ward}: check maize before eating. Mouldy grain is not safe for people or animals.')
ON CONFLICT (hazard, severity, lang) DO UPDATE SET body = EXCLUDED.body;

SELECT alert_type, service, hazard, name, act_threshold
  FROM alert_types ORDER BY alert_type;

-- Completeness check. Every hazard must have warning and watch, in Swahili and English:
-- four rows each. A hazard with three is an alert that will never be written, and the
-- drafting query cannot tell you that, because a missing row is an empty join and not an
-- error. This raises instead, naming the gap.
DO $$
DECLARE
  gap TEXT;
BEGIN
  SELECT string_agg(t.hazard || ' (' || COALESCE(c.n, 0) || '/4)', ', ' ORDER BY t.hazard)
    INTO gap
    FROM (SELECT DISTINCT hazard FROM alert_types WHERE hazard IS NOT NULL) t
    LEFT JOIN (SELECT hazard, COUNT(*) AS n FROM alert_template GROUP BY hazard) c
           ON c.hazard = t.hazard
   WHERE COALESCE(c.n, 0) < 4;

  IF gap IS NOT NULL THEN
    RAISE EXCEPTION 'incomplete SMS copy for: %', gap
      USING HINT = 'each hazard needs warning and watch, in sw and en';
  END IF;

  RAISE NOTICE 'SMS copy complete: every hazard has warning and watch in both languages';
END $$;

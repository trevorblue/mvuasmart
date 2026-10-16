-- Ngao fix 2 of 4: stop demo rows from reading as real, and keep them off the scorecard.
--
-- The demo load inserted 122 messages marked DELIVERED and 32 alerts marked SENT, and
-- assigned approvals by arithmetic on the alert id (MOD(alert_id,4)=0 -> SENT, and so
-- on). None of that happened. If the scorecard counts them, the published hit rate is
-- fabricated, which is the one thing Ngao promises not to do.
--
-- This marks every unreal row as a demo row and rebuilds v_scorecard to exclude them.
-- Safe to re-run.

-- Guarded so the script really is safe to re-run: a bare ALTER TABLE ADD fails with
-- ORA-01430 once the column exists, which would stop the rest of the script.
DECLARE
  n NUMBER;
BEGIN
  SELECT COUNT(*) INTO n FROM user_tab_columns
   WHERE table_name = 'ALERTS' AND column_name = 'IS_DEMO';
  IF n = 0 THEN
    EXECUTE IMMEDIATE 'ALTER TABLE alerts ADD (is_demo CHAR(1) DEFAULT ''N'' '
      || 'CHECK (is_demo IN (''Y'',''N'')))';
  END IF;
  SELECT COUNT(*) INTO n FROM user_tab_columns
   WHERE table_name = 'MESSAGES' AND column_name = 'IS_DEMO';
  IF n = 0 THEN
    EXECUTE IMMEDIATE 'ALTER TABLE messages ADD (is_demo CHAR(1) DEFAULT ''N'' '
      || 'CHECK (is_demo IN (''Y'',''N'')))';
  END IF;
END;
/

-- Messages invented by the load script carry the DEMO- provider id.
UPDATE messages SET is_demo = 'Y'
 WHERE provider_msg_id LIKE 'DEMO-%' OR phone LIKE '+2547000%';

-- An alert is a demo alert if its subscriber is a demo subscriber, or it was approved
-- by the replay, or its message was invented.
UPDATE alerts a SET is_demo = 'Y'
 WHERE a.approved_by = 'REPLAY_DEMO'
    OR EXISTS (SELECT 1 FROM subscribers s
                WHERE s.subscriber_id = a.subscriber_id AND s.is_demo = 'Y')
    OR EXISTS (SELECT 1 FROM messages m
                WHERE m.message_id = a.message_id AND m.is_demo = 'Y');

-- The scorecard is the public promise: only real, graded alerts may appear.
-- Replay alerts are shown separately, clearly labelled as a replay.
CREATE OR REPLACE VIEW v_scorecard AS
SELECT a.alert_type,
       t.name                         AS alert_name,
       TRUNC(a.created_at, 'IW')      AS period,
       COUNT(*)                       AS alerts_sent,
       SUM(CASE WHEN o.hit = 'Y' THEN 1 ELSE 0 END) AS hits,
       SUM(CASE WHEN o.hit = 'N' THEN 1 ELSE 0 END) AS false_alarms,
       SUM(CASE WHEN o.hit IS NULL THEN 1 ELSE 0 END) AS not_yet_graded,
       ROUND(AVG(o.lead_days), 1)     AS avg_lead_days
  FROM alerts a
  JOIN alert_types t ON t.alert_type = a.alert_type
  LEFT JOIN outcomes o ON o.alert_id = a.alert_id
 WHERE a.status = 'SENT'
   AND a.is_demo = 'N'
 GROUP BY a.alert_type, t.name, TRUNC(a.created_at, 'IW');

-- Replays are evidence too, but they must never be mixed with live performance.
CREATE OR REPLACE VIEW v_replay_scorecard AS
SELECT r.alert_type, t.name AS alert_name, w.county,
       COUNT(DISTINCT r.ward_id)                                   AS wards_scored,
       COUNT(DISTINCT CASE WHEN r.decision = 'ACT' THEN r.ward_id END) AS wards_flagged,
       MIN(CASE WHEN r.decision = 'ACT' THEN r.score_date END)     AS first_act,
       r.model_version
  FROM risk_scores r
  JOIN wards w       ON w.ward_id = r.ward_id
  JOIN alert_types t ON t.alert_type = r.alert_type
 WHERE r.is_replay = 'Y'
 GROUP BY r.alert_type, t.name, w.county, r.model_version;

COMMIT;

SELECT 'demo alerts'   AS what, COUNT(*) AS n FROM alerts   WHERE is_demo = 'Y'
UNION ALL SELECT 'real alerts',   COUNT(*) FROM alerts   WHERE is_demo = 'N'
UNION ALL SELECT 'demo messages', COUNT(*) FROM messages WHERE is_demo = 'Y';

-- B3 stage 2: the livestock signal, from reports Ngao already collects.
--
-- Port of db/fixes/05_rvf_syndromic_feed.sql. Translated: TRUNC(date) -> date_trunc or a
-- cast to DATE, NVL -> COALESCE, LISTAGG(... ) WITHIN GROUP -> string_agg(... ORDER BY),
-- TO_CHAR(json) -> payload::text.
--
-- The problem this solves
-- -----------------------
-- B3 Rift Valley fever is a two-stage rule. Stage 1 is satellite weather and vegetation,
-- and it works: it ranked the outbreak county highest in 2018 and stayed quiet in 2017,
-- a season with no outbreak. Stage 2 is the instruction that matters to a herder - give
-- the animals the vaccine now - and it needs to know animals are ALREADY SICK, which no
-- satellite can see.
--
-- We looked for that data outside Ngao and did not find it. Kenya's veterinary syndromic
-- surveillance is partner-run with no public portal, and WOAH's WAHIS database returns no
-- Kenya Rift Valley fever events at all.
--
-- Ngao already collects it. The USSD flow lets a co-op member report a livestock problem,
-- a vet confirms or rejects it, and the result lands in `reports`: abortions and young
-- stock deaths, per ward, dated, counted and vet-confirmed. That is exactly the field
-- stage 2 was waiting for, and rules.rvf_risk() already accepts it as an optional
-- `syndromic` frame of ward_id / report_date / reports.
--
-- Why this is defensible
-- ----------------------
-- This is not a substitute for national surveillance and is not presented as one. It is a
-- parallel community-reporting channel, which is what Kenya's Directorate of Veterinary
-- Services itself activated in May 2018 - and those community reports preceded the first
-- human case by about a week, while our weather signal trailed it by a week.
--
-- Two safeguards, both deliberate:
--   * Only ACCEPTED, AUTO_ACCEPTED or CORRECTED reports count. A NEEDS_REVIEW report is a
--     rumour and a REJECTED one has been looked at and dismissed. A rumour must never
--     trigger a vaccination message, which is the whole reason the review step exists.
--   * Only livestock syndromes count. Crop reports - wet grain, armyworm, flooding - are
--     real and useful and have nothing to do with Rift Valley fever.
--
-- Safe to re-run.

-- Dropped first, for the same reason as the views in 01_schema.sql.
DROP VIEW IF EXISTS v_rvf_decision  CASCADE;
DROP VIEW IF EXISTS v_rvf_syndromic CASCADE;

CREATE VIEW v_rvf_syndromic AS
SELECT
    r.ward_id,
    r.created_at::date                      AS report_date,
    COUNT(*)                                AS reports,
    SUM(COALESCE(r.report_count, 1))        AS animals_affected,
    string_agg(DISTINCT r.report_type, ',' ORDER BY r.report_type) AS syndromes,
    MIN(r.created_at)                       AS first_report_at
  FROM reports r
 WHERE r.review_status IN ('ACCEPTED', 'AUTO_ACCEPTED', 'CORRECTED')
   AND (
        -- The Rift Valley fever syndromes as the published surveillance defines them:
        -- abortions, deaths of young animals, and haemorrhagic signs. Matched on the
        -- report type and, as a fallback, on the free-text payload, because an abortion
        -- is often described in symptoms rather than chosen from the menu. A dedicated
        -- USSD option for abortions would make this exact instead of approximate.
        lower(r.report_type) IN (
            'abortion', 'abortions', 'dead_animals', 'dead_young',
            'livestock_death', 'rvf', 'rvf_suspected', 'haemorrhage'
        )
        OR lower(COALESCE(r.payload::text, '')) ~
             'abortion|aborted|dead.{0,12}(young|stock|animal)|haemorrhag|hemorrhag'
       )
 GROUP BY r.ward_id, r.created_at::date;

-- COMMENT ON ... IS takes a string constant, not an expression, so this is one literal.
COMMENT ON VIEW v_rvf_syndromic IS 'Vet-confirmed livestock syndromic reports per ward per day. Feeds B3 stage 2. Only confirmed reports: a rumour must not trigger a vaccination message.';

-- B3 as it is actually issued. Stage 1 alone can only ever say WATCH, and the ACT message
-- is structurally unreachable without a confirmed report on the ground. That is not a
-- policy written in a document, it is the CASE expression below.
CREATE VIEW v_rvf_decision AS
SELECT r.ward_id, r.score_date, r.probability AS weather_probability,
       COALESCE(s.reports, 0)        AS confirmed_reports_21d,
       COALESCE(s.animals, 0)        AS animals_affected_21d,
       CASE
         WHEN r.probability >= 0.60 AND COALESCE(s.reports, 0) >= 1 THEN 'ACT'
         WHEN r.probability >= 0.35                                  THEN 'WATCH'
         ELSE 'NONE'
       END AS decision,
       CASE
         WHEN r.probability >= 0.60 AND COALESCE(s.reports, 0) >= 1
           THEN 'herder,health_promoter'
         WHEN r.probability >= 0.35 THEN 'herder,committee'
         ELSE NULL
       END AS audience,
       CASE
         WHEN r.probability >= 0.60 AND COALESCE(s.reports, 0) = 0
           THEN 'weather favours RVF but no confirmed livestock report; '
             || 'vaccination cannot be advised on satellite data alone'
         ELSE NULL
       END AS abstain_reason
  FROM risk_scores r
  LEFT JOIN (
        SELECT ward_id, SUM(reports) AS reports, SUM(animals_affected) AS animals
          FROM v_rvf_syndromic
         WHERE report_date > CURRENT_DATE - 21     -- rules.SYNDROMIC_WINDOW_DAYS
         GROUP BY ward_id) s ON s.ward_id = r.ward_id
 WHERE r.alert_type = 'B3' AND r.is_replay = FALSE;

-- What is actually there, so nobody has to guess whether the feed is live.
SELECT COUNT(*)                AS report_days,
       COUNT(DISTINCT ward_id) AS wards,
       MIN(report_date)        AS earliest,
       MAX(report_date)        AS latest,
       SUM(animals_affected)   AS animals
  FROM v_rvf_syndromic;

-- Coverage. B3 stage 2 can only fire where somebody is reporting, so this says where the
-- service has eyes on the ground and where it does not.
SELECT w.county,
       COUNT(DISTINCT w.ward_id) AS wards_total,
       COUNT(DISTINCT s.ward_id) AS wards_reporting,
       ROUND(100.0 * COUNT(DISTINCT s.ward_id)
             / NULLIF(COUNT(DISTINCT w.ward_id), 0), 1) AS pct_covered
  FROM wards w
  LEFT JOIN v_rvf_syndromic s ON s.ward_id = w.ward_id
 GROUP BY w.county
 ORDER BY w.county;

-- Ngao fix 5 of 5: switch on B3 stage 2 using reports Ngao already collects.
--
-- The problem this solves
-- -----------------------
-- B3 Rift Valley fever is a two-stage rule. Stage 1 is satellite weather and vegetation,
-- and it works: it ranks the outbreak county highest and stays quiet in a season with no
-- outbreak. Stage 2 is the instruction that matters to a herder - "vaccinate now" - and
-- it needs to know that animals are ALREADY SICK, which no satellite can see.
--
-- We looked for that data outside Ngao and could not find it. Kenya's veterinary
-- syndromic surveillance (the KABS mobile system) is partner-run with no public portal,
-- and WOAH's WAHIS database returns no Kenya RVF events at all.
--
-- It turns out Ngao already collects it. The USSD flow lets a co-op member report
-- livestock problems, a vet confirms or rejects each one, and the result lands in
-- `reports`. A real row on the dashboard today reads:
--
--     Labasigale | Tana Pastoralists Cooperative | Rift Valley fever (suspected)
--     LIVESTOCK | 4 | "Abortions in goats/sheep, sudden deaths in young stock"
--     OTP verified | VET_CONFIRMED
--
-- Abortions and young-stock deaths, per ward, dated, counted and vet-confirmed. That is
-- exactly the field stage 2 was waiting for, and `rules.rvf_risk()` already takes it as
-- an optional `syndromic` frame of ward_id / report_date / reports.
--
-- Why this is defensible
-- ----------------------
-- This is not a substitute for national surveillance, and it is not presented as one.
-- It is a parallel community-reporting channel - which is exactly what Kenya's
-- Directorate of Veterinary Services itself activated in May 2018, and those community
-- reports preceded the first human case by about a week while our weather signal
-- trailed it by a week.
--
-- Two safeguards, both deliberate:
--   * Only ACCEPTED, AUTO_ACCEPTED or CORRECTED reports count. A NEEDS_REVIEW report is
--     a rumour; a REJECTED one has been looked at and dismissed. A rumour must never
--     trigger a vaccination message, which is why the review step exists at all.
--   * Only livestock syndromes count. Crop reports (wet grain, armyworm, flooding) are
--     real and useful, and have nothing to do with Rift Valley fever.
--
-- Safe to re-run.

CREATE OR REPLACE VIEW v_rvf_syndromic AS
SELECT
    r.ward_id,
    TRUNC(r.created_at)                AS report_date,
    COUNT(*)                           AS reports,
    SUM(NVL(r.report_count, 1))        AS animals_affected,
    LISTAGG(DISTINCT r.report_type, ',')
      WITHIN GROUP (ORDER BY r.report_type) AS syndromes,
    MIN(r.created_at)                  AS first_report_at
  FROM reports r
 WHERE r.review_status IN ('ACCEPTED', 'AUTO_ACCEPTED', 'CORRECTED')
   AND (
        -- The RVF syndromes, as the published surveillance defines them: abortions,
        -- deaths of young animals, and haemorrhagic signs. Matched on the report type
        -- and, as a fallback, on the free-text payload, because an abortion is often
        -- described in symptoms rather than chosen from the menu. Adding a dedicated
        -- USSD option for abortions would make this exact instead of approximate.
        LOWER(r.report_type) IN (
            'abortion', 'abortions', 'dead_animals', 'dead_young',
            'livestock_death', 'rvf', 'rvf_suspected', 'haemorrhage'
        )
        OR REGEXP_LIKE(
             LOWER(NVL(TO_CHAR(r.payload), '')),
             'abortion|aborted|dead.{0,12}(young|stock|animal)|haemorrhag|hemorrhag'
           )
       )
 GROUP BY r.ward_id, TRUNC(r.created_at);

COMMENT ON TABLE v_rvf_syndromic IS
  'Vet-confirmed livestock syndromic reports per ward per day. Feeds B3 stage 2. '
  || 'Only confirmed reports: a rumour must not trigger a vaccination message.';

-- What is actually there, so nobody has to guess whether the feed is live.
SELECT COUNT(*)                        AS report_days,
       COUNT(DISTINCT ward_id)         AS wards,
       MIN(report_date)                AS earliest,
       MAX(report_date)                AS latest,
       SUM(animals_affected)           AS animals
  FROM v_rvf_syndromic;

-- Coverage check. B3 stage 2 can only fire where somebody is reporting, so this says
-- where the service currently has eyes on the ground and where it does not.
SELECT w.county,
       COUNT(DISTINCT w.ward_id)                                   AS wards_total,
       COUNT(DISTINCT s.ward_id)                                   AS wards_reporting,
       ROUND(100 * COUNT(DISTINCT s.ward_id)
             / NULLIF(COUNT(DISTINCT w.ward_id), 0), 1)            AS pct_covered
  FROM wards w
  LEFT JOIN v_rvf_syndromic s ON s.ward_id = w.ward_id
 GROUP BY w.county
 ORDER BY w.county;

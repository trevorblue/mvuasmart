-- Ngao / MvuaSmart: PostgreSQL schema. Port of db/schema.sql (Oracle ADB) so the
-- project runs with no Oracle account, no wallet and no APEX.
--
-- What changed from the Oracle file, and why
-- -----------------------------------------
--   VARCHAR2(n)                  -> VARCHAR(n)
--   NUMBER / NUMBER(p,s)         -> NUMERIC / NUMERIC(p,s); ids -> BIGINT
--   GENERATED ALWAYS AS IDENTITY -> BIGSERIAL (same effect, no Oracle-only clause)
--   CHAR(1) 'Y'/'N'              -> BOOLEAN. Oracle has no boolean type; Postgres does,
--                                   so the API and dashboard read a real true/false.
--   TIMESTAMP WITH TIME ZONE
--     DEFAULT SYSTIMESTAMP       -> TIMESTAMPTZ DEFAULT now()
--   JSON                         -> JSONB (indexable, and the natural Postgres type)
--   CLOB                         -> TEXT
--   SDO_GEOMETRY                 -> dropped. The boundary polygon was only ever read by
--                                   SDO_UTIL.TO_GEOJSON for the APEX map. The dashboard
--                                   here plots ward centroids, which are already columns.
--                                   Add PostGIS later if a filled choropleth is wanted.
--   TRUNC(SYSDATE)               -> CURRENT_DATE
--   NVL(a,b)                     -> COALESCE(a,b)
--   TRUNC(ts,'IW')               -> date_trunc('week', ts)
--
-- Nothing about the models changes. The coefficients in 03_model_scoring.sql are the
-- same numbers Oracle would have scored with, and EXP/SUM/JOIN are standard SQL.
--
-- Safe to re-run: every object is CREATE ... IF NOT EXISTS or CREATE OR REPLACE.

-- ===== Reference =====
CREATE TABLE IF NOT EXISTS wards (
  ward_id        BIGINT PRIMARY KEY,
  county         VARCHAR(60)  NOT NULL,
  ward_name      VARCHAR(100) NOT NULL,
  centroid_lat   NUMERIC(9,6),
  centroid_lon   NUMERIC(9,6),
  area_km2       NUMERIC,
  -- The ward outline, as a GeoJSON geometry. docs/ARCHITECTURE.md and the APEX page
  -- spec both call for a polygon layer coloured by decision, not a scatter of dots, and
  -- a herder needs to see which PART of the ward floods. Oracle held this in
  -- SDO_GEOMETRY and the APEX map read SDO_UTIL.TO_GEOJSON(boundary); storing the
  -- GeoJSON directly skips that conversion and needs no spatial extension.
  boundary       JSONB
);

ALTER TABLE wards ADD COLUMN IF NOT EXISTS boundary JSONB;

CREATE TABLE IF NOT EXISTS alert_types (
  -- 6, not 3. B4_OBS is a real code: the OBSERVED drought index, as opposed to B4's
  -- 48-day forecast. The Oracle schema allowed 3 and would have rejected it.
  alert_type      VARCHAR(6) PRIMARY KEY,            -- A1..A5, B1..B4, B4_OBS, C1..C3
  service         VARCHAR(10) NOT NULL CHECK (service IN ('FARM','HERD','HEALTH')),
  name            VARCHAR(60) NOT NULL,
  hazard          VARCHAR(30),
  act_threshold   NUMERIC(4,3),
  watch_threshold NUMERIC(4,3),
  cooldown_hours  NUMERIC DEFAULT 48,
  overrides_cap   BOOLEAN DEFAULT FALSE,             -- floods and disease ignore the weekly cap
  audience_roles  VARCHAR(200),
  template_sw     VARCHAR(480),
  template_en     VARCHAR(480)
);

CREATE TABLE IF NOT EXISTS alert_template (
  template_id BIGSERIAL PRIMARY KEY,
  hazard      VARCHAR(30) NOT NULL,
  severity    VARCHAR(16) NOT NULL,
  lang        CHAR(2) NOT NULL CHECK (lang IN ('sw','en')),
  body        VARCHAR(480) NOT NULL,
  CONSTRAINT uq_alert_template UNIQUE (hazard, severity, lang)
);

CREATE TABLE IF NOT EXISTS app_users (
  user_id   BIGSERIAL PRIMARY KEY,
  username  VARCHAR(100) UNIQUE NOT NULL,
  app_role  VARCHAR(20) NOT NULL CHECK (app_role IN
              ('ADMIN','AGRI_OFFICER','VET','HEALTH','DISASTER','COOP','OPERATOR','COMMITTEE','JUDGE')),
  county    VARCHAR(60)
);

-- ===== Time series =====
CREATE TABLE IF NOT EXISTS ward_features_daily (
  ward_id          BIGINT NOT NULL REFERENCES wards,
  feature_date     DATE   NOT NULL,      -- the day the value describes
  available_date   DATE   NOT NULL,      -- first day it could have been known (leakage guard)
  rain_1d_mm NUMERIC, rain_3d_mm NUMERIC, rain_7d_mm NUMERIC,
  rain_14d_mm NUMERIC, rain_30d_mm NUMERIC, rain_anom_30d NUMERIC,
  gfs_rain_d1_mm NUMERIC, gfs_rain_d2_mm NUMERIC, gfs_rain_d3_mm NUMERIC,
  gfs_rain_d4_mm NUMERIC, gfs_rain_d5_mm NUMERIC, gfs_rain_d7_mm NUMERIC,
  ecmwf_agreement  NUMERIC,
  soil_moist_top   NUMERIC, soil_moist_root NUMERIC,
  rh_mean_pct      NUMERIC, temp_mean_c NUMERIC,
  ndvi NUMERIC, ndvi_anom NUMERIC, vci3m NUMERIC, lst_k NUMERIC,
  flood_extent_pct NUMERIC, glofas_p_5yr NUMERIC,
  wet_bag_reports_3d NUMERIC, sick_animal_reports_7d NUMERIC,
  CONSTRAINT pk_wfd PRIMARY KEY (ward_id, feature_date)
);

-- The leakage guard as a constraint rather than as a convention. data/models/leakage.py
-- asserts the same thing in Python; this stops a bad row reaching the table at all.
ALTER TABLE ward_features_daily DROP CONSTRAINT IF EXISTS ck_wfd_no_leakage;
ALTER TABLE ward_features_daily
  ADD CONSTRAINT ck_wfd_no_leakage CHECK (available_date >= feature_date);

CREATE TABLE IF NOT EXISTS forecasts (
  ward_id        BIGINT NOT NULL REFERENCES wards,
  source         VARCHAR(10) NOT NULL CHECK (source IN ('GFS','ECMWF','GLOFAS')),
  issue_date     DATE NOT NULL,
  lead_day       NUMERIC NOT NULL,
  available_date DATE NOT NULL,
  rain_mm        NUMERIC,
  value_json     JSONB,
  CONSTRAINT pk_fc PRIMARY KEY (ward_id, source, issue_date, lead_day)
);

-- ===== Decisions =====
CREATE TABLE IF NOT EXISTS risk_scores (
  score_id       BIGSERIAL PRIMARY KEY,
  ward_id        BIGINT NOT NULL REFERENCES wards,
  score_date     DATE   NOT NULL,
  alert_type     VARCHAR(6) NOT NULL REFERENCES alert_types,
  raw_score      NUMERIC,
  probability    NUMERIC(5,4),                        -- calibrated, 0..1
  -- NULL unless it means something. A number here is a measured interval, never decoration.
  confidence_pct   NUMERIC(4),
  confidence_basis VARCHAR(200),
  decision       VARCHAR(7) NOT NULL CHECK (decision IN ('ACT','WATCH','ABSTAIN','NONE')),
  abstain_reason VARCHAR(200),
  model_version  VARCHAR(60),
  validation     VARCHAR(400),                        -- how this type was proven, or that it was not
  is_replay      BOOLEAN DEFAULT FALSE,
  is_demo        BOOLEAN DEFAULT FALSE,
  -- The newest input date behind this score. score_date is when the score was ISSUED;
  -- this is how old the evidence under it is. Added 22 Dec 2026, when a run showed that
  -- rows stamped 15 October had been computed from the 31 January forecast: the only way
  -- to tell a real forecast from a stale re-score is to record both dates.
  features_as_of DATE,
  created_at     TIMESTAMPTZ DEFAULT now(),
  CONSTRAINT uq_rs UNIQUE (ward_id, score_date, alert_type, is_replay)
);

-- Safe to re-run on a database created before the column existed.
ALTER TABLE risk_scores ADD COLUMN IF NOT EXISTS features_as_of DATE;

-- Demo data may fill a screen. It may never produce a performance number. A demo row
-- carrying a confidence percentage is exactly that mistake, so the database refuses it.
ALTER TABLE risk_scores DROP CONSTRAINT IF EXISTS ck_rs_demo_no_confidence;
ALTER TABLE risk_scores
  ADD CONSTRAINT ck_rs_demo_no_confidence
  CHECK (NOT (is_demo AND confidence_pct IS NOT NULL));

CREATE TABLE IF NOT EXISTS cooperatives (
  coop_id        BIGSERIAL PRIMARY KEY,
  coop_name      VARCHAR(100) NOT NULL,
  ward_id        BIGINT REFERENCES wards,
  county         VARCHAR(60),
  contact_phone  VARCHAR(16),
  members        NUMERIC,
  is_demo        BOOLEAN DEFAULT TRUE,
  short_name     VARCHAR(24),
  sub_county     VARCHAR(60),
  location_basis VARCHAR(10) CHECK (location_basis IN ('STATED','INFERRED','CONFIRMED')),
  coop_type      VARCHAR(20),
  source_url     VARCHAR(400)
);

-- ===== People and conversations =====
CREATE TABLE IF NOT EXISTS subscribers (
  subscriber_id  BIGSERIAL PRIMARY KEY,
  phone          VARCHAR(16) UNIQUE NOT NULL,         -- E.164
  ward_id        BIGINT REFERENCES wards,
  coop_id        BIGINT REFERENCES cooperatives,
  membership_no  VARCHAR(20),
  role           VARCHAR(16) CHECK (role IN
                   ('farmer','herder','both','health_promoter','operator','committee')),
  preferred_lang CHAR(2) DEFAULT 'sw' NOT NULL CHECK (preferred_lang IN ('sw','en')),
  consent_at     TIMESTAMPTZ,
  status         VARCHAR(10) DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','STOPPED')),
  is_demo        BOOLEAN DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS farms (
  farm_id       BIGSERIAL PRIMARY KEY,
  subscriber_id BIGINT NOT NULL REFERENCES subscribers,
  ward_id       BIGINT NOT NULL REFERENCES wards,
  crop          VARCHAR(30) DEFAULT 'maize',
  est_bags      NUMERIC
);

CREATE TABLE IF NOT EXISTS herds (
  herd_id       BIGSERIAL PRIMARY KEY,
  subscriber_id BIGINT NOT NULL REFERENCES subscribers,
  ward_id       BIGINT NOT NULL REFERENCES wards,
  species       VARCHAR(10) CHECK (species IN ('cattle','goats','sheep','camels')),
  head_count    NUMERIC,
  tlu           NUMERIC                                -- cattle 0.7, shoat 0.1, camel 1.0
);

CREATE TABLE IF NOT EXISTS messages (
  message_id      BIGSERIAL PRIMARY KEY,
  direction       VARCHAR(3) NOT NULL CHECK (direction IN ('IN','OUT')),
  channel         VARCHAR(4) NOT NULL CHECK (channel IN ('SMS','USSD')),
  phone           VARCHAR(16) NOT NULL,
  subscriber_id   BIGINT REFERENCES subscribers,
  alert_id        BIGINT,                              -- FK added once alerts exists
  body            VARCHAR(1000),
  provider_msg_id VARCHAR(100),
  cost            VARCHAR(20),                         -- what the gateway charged, verbatim
  status          VARCHAR(12) DEFAULT 'QUEUED' CHECK (status IN
                    ('QUEUED','SENT','DELIVERED','FAILED','RECEIVED')),
  created_at      TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS alerts (
  alert_id      BIGSERIAL PRIMARY KEY,
  score_id      BIGINT REFERENCES risk_scores,
  subscriber_id BIGINT REFERENCES subscribers,
  alert_type    VARCHAR(6) NOT NULL REFERENCES alert_types,
  ward_id       BIGINT NOT NULL REFERENCES wards,
  hazard        VARCHAR(30),
  severity      VARCHAR(16),
  lang          CHAR(2) CHECK (lang IN ('sw','en')),
  body          VARCHAR(480),                           -- the rendered SMS an officer approves
  status        VARCHAR(16) DEFAULT 'PENDING_APPROVAL' CHECK (status IN
                  ('PENDING_APPROVAL','APPROVED','REJECTED','SENT','SUPPRESSED','CREATED','QUEUED')),
  created_at    TIMESTAMPTZ DEFAULT now(),
  approved_by   VARCHAR(100),
  approved_at   TIMESTAMPTZ,
  sent_at       TIMESTAMPTZ
);

ALTER TABLE messages DROP CONSTRAINT IF EXISTS fk_msg_alert;
ALTER TABLE messages ADD CONSTRAINT fk_msg_alert
  FOREIGN KEY (alert_id) REFERENCES alerts (alert_id);

CREATE TABLE IF NOT EXISTS ussd_sessions (
  session_id    VARCHAR(100) PRIMARY KEY,
  subscriber_id BIGINT REFERENCES subscribers,
  phone         VARCHAR(16) NOT NULL,
  last_text     VARCHAR(200),
  -- How many leading choices in `text` belong to the language screen rather than to the
  -- menu. Africa's Talking resends the WHOLE input history on every step, so once the
  -- language has been stored the digit that chose it is still at the front of the string
  -- and must still be skipped - for this session only. Without this, every screen after
  -- the language choice is read one position out.
  lang_steps    SMALLINT DEFAULT 0,
  updated_at    TIMESTAMPTZ DEFAULT now()
);

ALTER TABLE ussd_sessions ADD COLUMN IF NOT EXISTS lang_steps SMALLINT DEFAULT 0;

CREATE TABLE IF NOT EXISTS reports (
  report_id     BIGSERIAL PRIMARY KEY,
  message_id    BIGINT REFERENCES messages,
  ward_id       BIGINT REFERENCES wards,
  report_type   VARCHAR(20) NOT NULL,
  report_count  NUMERIC,
  unit          VARCHAR(10),
  payload       JSONB,
  ai_confidence NUMERIC(4,3),
  source        VARCHAR(12) DEFAULT 'USSD' CHECK (source IN ('SMS_AI','SMS_KEYWORD','USSD')),
  review_status VARCHAR(14) DEFAULT 'NEEDS_REVIEW' CHECK (review_status IN
                  ('AUTO_ACCEPTED','NEEDS_REVIEW','ACCEPTED','CORRECTED','REJECTED')),
  reviewed_by   BIGINT REFERENCES app_users,
  created_at    TIMESTAMPTZ DEFAULT now()
);

-- ===== Dryers (A5) =====
CREATE TABLE IF NOT EXISTS collection_points (
  point_id   BIGSERIAL PRIMARY KEY,
  ward_id    BIGINT NOT NULL REFERENCES wards,
  point_name VARCHAR(100) NOT NULL,
  lat NUMERIC(9,6), lon NUMERIC(9,6),
  kind       VARCHAR(20)
);

-- 'ward_centroid' is added to the allowed kinds, and it is an honest category rather
-- than a fudge. Nobody publishes a list of the markets, co-op stores and school yards
-- where Kenyan farmers actually bring grain, so routing had nothing to route BETWEEN.
--
-- A ward centroid is a real, computed point - the middle of a real boundary polygon -
-- so a route built on it has true distances and a true ordering. What it is not is the
-- actual spot a lorry should stop. Naming the kind 'ward_centroid' keeps that distinction
-- on the row, so nobody mistakes it for a surveyed location, and replacing it later with
-- a real market list changes the data and not the code.
ALTER TABLE collection_points DROP CONSTRAINT IF EXISTS collection_points_kind_check;
ALTER TABLE collection_points DROP CONSTRAINT IF EXISTS ck_cp_kind;
ALTER TABLE collection_points ADD CONSTRAINT ck_cp_kind
  CHECK (kind IN ('market','coop_store','school','depot','ward_centroid'));

ALTER TABLE collection_points ADD COLUMN IF NOT EXISTS is_derived BOOLEAN DEFAULT FALSE;
ALTER TABLE collection_points ADD COLUMN IF NOT EXISTS source VARCHAR(200);

CREATE UNIQUE INDEX IF NOT EXISTS uq_cp_ward_name
  ON collection_points (ward_id, point_name);

-- Route stops need a distance and a running time for the route to mean anything.
ALTER TABLE route_stops ADD COLUMN IF NOT EXISTS leg_km        NUMERIC;
ALTER TABLE route_stops ADD COLUMN IF NOT EXISTS cumulative_km NUMERIC;
ALTER TABLE route_stops ADD COLUMN IF NOT EXISTS ward_id       BIGINT REFERENCES wards;
ALTER TABLE routes      ADD COLUMN IF NOT EXISTS total_km      NUMERIC;
ALTER TABLE routes      ADD COLUMN IF NOT EXISTS uses_demo_data BOOLEAN DEFAULT FALSE;
ALTER TABLE routes      ADD COLUMN IF NOT EXISTS notes         TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS uq_route_day ON routes (dryer_id, route_date);
CREATE UNIQUE INDEX IF NOT EXISTS uq_route_stop ON route_stops (route_id, point_id);

CREATE TABLE IF NOT EXISTS dryers (
  dryer_id        BIGSERIAL PRIMARY KEY,
  name            VARCHAR(60),
  operator_phone  VARCHAR(16),
  tonnes_per_hour NUMERIC,
  hours_per_day   NUMERIC,
  is_placeholder  BOOLEAN DEFAULT TRUE   -- label demo capacity honestly
);

-- The real dryer register, from data/reference/dryers/dryer_sites.csv.
--
-- Four NCPB sites are documented, each with a cited source in `evidence`. What is NOT
-- documented anywhere is their throughput, their opening hours, their phone number and
-- their exact coordinates - so those fields are filled from the demo file and
-- `demo_fields` names, per site, exactly which ones were invented.
--
-- That per-FIELD honesty is the point. A site is not simply "real" or "fake": NCPB Ziwa
-- is a real depot with a real dryer at a guessed capacity. Marking the whole row demo
-- would throw away a true fact; marking it real would launder an invented one. So the
-- row is loaded with both, and anything reading it can tell which half is which.
ALTER TABLE dryers ADD COLUMN IF NOT EXISTS site_id      VARCHAR(20);
ALTER TABLE dryers ADD COLUMN IF NOT EXISTS operator     VARCHAR(60);
ALTER TABLE dryers ADD COLUMN IF NOT EXISTS county       VARCHAR(60);
ALTER TABLE dryers ADD COLUMN IF NOT EXISTS ward_id      BIGINT REFERENCES wards;
ALTER TABLE dryers ADD COLUMN IF NOT EXISTS has_dryer    VARCHAR(12);
ALTER TABLE dryers ADD COLUMN IF NOT EXISTS aflatoxin_lab BOOLEAN;
ALTER TABLE dryers ADD COLUMN IF NOT EXISTS charge_kes_per_moisture_point NUMERIC;
ALTER TABLE dryers ADD COLUMN IF NOT EXISTS intake_moisture_target_pct NUMERIC;
ALTER TABLE dryers ADD COLUMN IF NOT EXISTS max_accepted_moisture_pct  NUMERIC;
ALTER TABLE dryers ADD COLUMN IF NOT EXISTS lat          NUMERIC(9,6);
ALTER TABLE dryers ADD COLUMN IF NOT EXISTS lon          NUMERIC(9,6);
ALTER TABLE dryers ADD COLUMN IF NOT EXISTS operating_hours VARCHAR(20);
ALTER TABLE dryers ADD COLUMN IF NOT EXISTS data_status  VARCHAR(40);
ALTER TABLE dryers ADD COLUMN IF NOT EXISTS evidence     TEXT;
ALTER TABLE dryers ADD COLUMN IF NOT EXISTS demo_fields  TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS uq_dryer_site ON dryers (site_id);

-- The booking plan data/models/dryer_booking.py produces: which ward goes to which site,
-- when to leave, how many bags. uses_demo_data carries through from the site, so a plan
-- built on an invented capacity says so on its own row.
CREATE TABLE IF NOT EXISTS dryer_plan (
  plan_id        BIGSERIAL PRIMARY KEY,
  plan_date      DATE NOT NULL,
  ward_id        BIGINT NOT NULL REFERENCES wards,
  alert_type     VARCHAR(6),
  probability    NUMERIC,
  site_id        VARCHAR(20),
  site_name      VARCHAR(60),
  distance_km    NUMERIC,
  leave_home_by  VARCHAR(8),
  slot_start     VARCHAR(8),
  slot_end       VARCHAR(8),
  bags_allocated NUMERIC,
  charge_kes_per_moisture_point NUMERIC,
  intake_moisture_target_pct    NUMERIC,
  contact_phone  VARCHAR(20),
  uses_demo_data BOOLEAN DEFAULT FALSE,
  demo_fields    TEXT,
  CONSTRAINT uq_dryer_plan UNIQUE (plan_date, ward_id, site_id)
);

CREATE INDEX IF NOT EXISTS ix_dryer_plan_date ON dryer_plan (plan_date);

CREATE TABLE IF NOT EXISTS routes (
  route_id   BIGSERIAL PRIMARY KEY,
  dryer_id   BIGINT NOT NULL REFERENCES dryers,
  route_date DATE NOT NULL,
  status     VARCHAR(10) DEFAULT 'PLANNED' CHECK (status IN ('PLANNED','NOTIFIED','DONE'))
);

CREATE TABLE IF NOT EXISTS route_stops (
  stop_id      BIGSERIAL PRIMARY KEY,
  route_id     BIGINT NOT NULL REFERENCES routes,
  point_id     BIGINT NOT NULL REFERENCES collection_points,
  stop_order   NUMERIC NOT NULL,
  eta          TIMESTAMPTZ,
  urgency      NUMERIC,
  planned_bags NUMERIC
);

CREATE TABLE IF NOT EXISTS bookings (
  booking_id    BIGSERIAL PRIMARY KEY,
  stop_id       BIGINT NOT NULL REFERENCES route_stops,
  subscriber_id BIGINT NOT NULL REFERENCES subscribers,
  bags          NUMERIC,
  fee_kes       NUMERIC,
  status        VARCHAR(10) DEFAULT 'OFFERED' CHECK (status IN
                  ('OFFERED','CONFIRMED','DRIED','NO_SHOW'))
);

-- ===== Drought (B4) =====
CREATE TABLE IF NOT EXISTS grazing_options (
  option_id      BIGSERIAL PRIMARY KEY,
  ward_id        BIGINT NOT NULL REFERENCES wards,
  area_name      VARCHAR(100),
  score          NUMERIC,
  weekly_tlu_cap NUMERIC,
  tlu_assigned   NUMERIC DEFAULT 0,
  week_start     DATE
);

-- ===== Truth and logs =====
CREATE TABLE IF NOT EXISTS outcomes (
  outcome_id   BIGSERIAL PRIMARY KEY,
  alert_id     BIGINT REFERENCES alerts,
  score_id     BIGINT REFERENCES risk_scores,          -- grade the quiet days too
  outcome_type VARCHAR(30),
  hit          BOOLEAN,
  lead_days    NUMERIC,
  tonnes_dried NUMERIC,
  observed_at  DATE
);

CREATE TABLE IF NOT EXISTS job_runs (
  job_id      BIGSERIAL PRIMARY KEY,
  job_name    VARCHAR(30) NOT NULL,
  params      JSONB,
  status      VARCHAR(10) DEFAULT 'RUNNING' CHECK (status IN ('RUNNING','DONE','FAILED')),
  summary     JSONB,
  error_text  VARCHAR(1000),
  started_at  TIMESTAMPTZ DEFAULT now(),
  finished_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS ix_rs_date      ON risk_scores (score_date, alert_type);
CREATE INDEX IF NOT EXISTS ix_rs_ward      ON risk_scores (ward_id, score_date);
CREATE INDEX IF NOT EXISTS ix_msg_alert    ON messages (alert_id);
CREATE INDEX IF NOT EXISTS ix_msg_phone    ON messages (phone, created_at);
CREATE INDEX IF NOT EXISTS ix_alerts_score ON alerts (score_id, lang);
CREATE INDEX IF NOT EXISTS ix_rep_ward     ON reports (ward_id, created_at);
CREATE INDEX IF NOT EXISTS ix_wfd_avail    ON ward_features_daily (available_date);

-- ===== Read contract =====
-- Dropped before being recreated, deliberately. CREATE OR REPLACE VIEW in PostgreSQL can
-- only ADD columns at the end: changing a column's name, type or position fails with
-- "cannot change name of view column". That turns an ordinary edit to a view into a hard
-- error on the second run, which is the opposite of safe to re-run. CASCADE because
-- v_rvf_decision in 04_rvf_syndromic.sql reads these, and it is recreated there anyway.
DROP VIEW IF EXISTS v_alert_audience   CASCADE;
DROP VIEW IF EXISTS v_scorecard        CASCADE;
DROP VIEW IF EXISTS v_wet_maize_points CASCADE;
DROP VIEW IF EXISTS v_review_queue     CASCADE;
DROP VIEW IF EXISTS v_reports_inbox    CASCADE;
DROP VIEW IF EXISTS v_ward_risk_map    CASCADE;

-- The API and the dashboard read these views and nothing else. Same shape the APEX pages
-- used, minus the geometry column.
CREATE OR REPLACE VIEW v_ward_risk_map AS
SELECT w.ward_id, w.ward_name, w.county, w.centroid_lat AS lat, w.centroid_lon AS lon,
       w.boundary AS boundary_geojson, w.area_km2,
       t.service, t.name AS alert_name, t.hazard,
       r.score_id, r.alert_type, r.score_date, r.probability, r.confidence_pct,
       r.confidence_basis, r.decision, r.abstain_reason, r.model_version,
       r.validation, r.is_demo,
       CASE r.decision WHEN 'ACT'     THEN '#D32F2F'
                       WHEN 'WATCH'   THEN '#F9A825'
                       WHEN 'ABSTAIN' THEN '#9E9E9E'
                       ELSE '#388E3C' END AS colour
  FROM wards w
  JOIN risk_scores r ON r.ward_id = w.ward_id AND r.is_replay = FALSE
  JOIN alert_types t ON t.alert_type = r.alert_type;

CREATE OR REPLACE VIEW v_reports_inbox AS
SELECT p.report_id, p.created_at AS received_at, w.ward_name, w.county,
       p.report_type, p.report_count, p.ai_confidence, p.review_status,
       w.centroid_lat AS lat, w.centroid_lon AS lon
  FROM reports p LEFT JOIN wards w ON w.ward_id = p.ward_id;

CREATE OR REPLACE VIEW v_review_queue AS
SELECT p.report_id, m.body AS raw_text, p.payload AS parsed_payload, p.ai_confidence,
       CASE WHEN p.ai_confidence < 0.7 THEN 'LOW_CONFIDENCE' ELSE 'UNKNOWN_TYPE' END AS reason
  FROM reports p LEFT JOIN messages m ON m.message_id = p.message_id
 WHERE p.review_status = 'NEEDS_REVIEW';

CREATE OR REPLACE VIEW v_wet_maize_points AS
SELECT c.point_id, c.point_name, c.ward_id, c.lat, c.lon,
       COALESCE((SELECT SUM(p.report_count) FROM reports p
                  WHERE p.ward_id = c.ward_id AND p.report_type = 'wet_bags'
                    AND p.review_status IN ('AUTO_ACCEPTED','ACCEPTED','CORRECTED')
                    AND p.created_at > now() - INTERVAL '3 days'), 0) AS wet_bags_3d,
       (SELECT MAX(r.probability) FROM risk_scores r
         WHERE r.ward_id = c.ward_id AND r.alert_type = 'A2'
           AND r.score_date = CURRENT_DATE) AS p_heavy_rain_48h
  FROM collection_points c;

CREATE OR REPLACE VIEW v_scorecard AS
SELECT a.alert_type, date_trunc('week', a.created_at) AS period,
       COUNT(*) AS alerts_sent,
       COUNT(*) FILTER (WHERE o.hit) AS hits,
       COUNT(*) FILTER (WHERE o.hit = FALSE) AS false_alarms,
       ROUND(AVG(o.lead_days), 1) AS avg_lead_days
  FROM alerts a LEFT JOIN outcomes o ON o.alert_id = a.alert_id
 WHERE a.status = 'SENT'
 GROUP BY a.alert_type, date_trunc('week', a.created_at);

-- Who an alert goes to. This replaces the audience_roles string the backend parsed by
-- hand, and puts the cooldown and the weekly cap in one place instead of three.
CREATE OR REPLACE VIEW v_alert_audience AS
SELECT r.score_id, r.ward_id, r.alert_type, r.decision, r.probability,
       s.subscriber_id, s.phone, s.preferred_lang, t.hazard, t.overrides_cap,
       t.cooldown_hours
  FROM risk_scores r
  JOIN alert_types t ON t.alert_type = r.alert_type
  JOIN subscribers s ON s.ward_id = r.ward_id
 WHERE r.is_replay = FALSE
   AND r.decision IN ('ACT','WATCH')
   AND s.status = 'ACTIVE'
   AND s.consent_at IS NOT NULL
   AND position(COALESCE(s.role, '~') in COALESCE(t.audience_roles, '')) > 0
   -- cooldown: nothing of this hazard to this phone inside the window
   AND NOT EXISTS (
         SELECT 1 FROM messages m
           JOIN alerts a ON a.alert_id = m.alert_id
          WHERE m.phone = s.phone
            AND a.alert_type = r.alert_type
            AND m.direction = 'OUT'
            AND m.created_at > now() - make_interval(hours => t.cooldown_hours::int))
   -- weekly cap of three, which floods and disease are allowed to override
   AND (t.overrides_cap OR (
         SELECT COUNT(*) FROM messages m
          WHERE m.phone = s.phone AND m.direction = 'OUT'
            AND m.created_at > now() - INTERVAL '7 days') < 3);

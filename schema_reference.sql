-- ============================================================================
--  REFERENCE schema for ne_stamp_concrete, the business's PostgreSQL database.
--  The tables already exist there; this file documents the columns the app's
--  PostgreSQL export writes to, and lets you spin up a throwaway copy for testing.
--
--  If the live database's column names or types ever change, update this file
--  and the export in db.py together.
-- ============================================================================

CREATE TABLE IF NOT EXISTS sources (
    id   serial PRIMARY KEY,
    name text UNIQUE NOT NULL
);
-- 1-Google 2-Facebook 3-Website 4-WordOfMouth 5-Contractor
-- 6-Repeat 7-YardSign 8-BusinessCard 9-Placemat
INSERT INTO sources (id, name) VALUES
 (1,'google'),(2,'facebook'),(3,'website'),(4,'word of mouth'),
 (5,'contractor'),(6,'repeat'),(7,'yard sign'),(8,'business card'),(9,'placemat')
ON CONFLICT (id) DO NOTHING;

CREATE TABLE IF NOT EXISTS leads (
    id            serial PRIMARY KEY,
    name          text,
    phone         text,
    mobile        text,
    email         text,
    address       text,
    city          text,
    zip           text,
    job_type      text,        -- driveway/patio/walkway/pool deck/steps/reseal/retaining wall/other
    concrete_type text,        -- stamped/plain/not specified
    addons        text,        -- left NULL for now
    source_id     integer REFERENCES sources(id),
    status        text DEFAULT 'new',  -- new/quote_sent/won/lost
    created_at    date DEFAULT CURRENT_DATE,
    latitude      double precision,    -- geocoded for the jobs map
    longitude     double precision,
    work_request  text,        -- what the customer is asking for / scope
    notes         text
);

-- If your leads table already exists, add the newer columns with:
--   ALTER TABLE leads ADD COLUMN IF NOT EXISTS mobile       text,
--                     ADD COLUMN IF NOT EXISTS email        text,
--                     ADD COLUMN IF NOT EXISTS city         text,
--                     ADD COLUMN IF NOT EXISTS zip          text,
--                     ADD COLUMN IF NOT EXISTS work_request text;

CREATE TABLE IF NOT EXISTS quotes (
    id            serial PRIMARY KEY,
    lead_id       integer NOT NULL REFERENCES leads(id),
    quote_amount  numeric(12,2),
    sent_date     date,
    accepted      boolean,
    accepted_date date,        -- NULL until accepted
    notes         text         -- quote breakdown
);

CREATE TABLE IF NOT EXISTS jobs (
    id              serial PRIMARY KEY,
    lead_id         integer NOT NULL REFERENCES leads(id),
    quote_id        integer REFERENCES quotes(id),
    contract_date   date,
    start_date      date,
    completion_date date,
    final_revenue   numeric(12,2),
    month           text,      -- January … December
    notes           text
);

CREATE TABLE IF NOT EXISTS job_specs (
    id                serial PRIMARY KEY,
    job_id            integer NOT NULL REFERENCES jobs(id),
    square_footage    numeric,
    water_in_pool     text,    -- yes/no/not applicable
    concrete_company  text,
    admixture_type    text,    -- accelerator/retarder/NULL
    admixture_amount  text,
    sealer_coats      integer,
    penetration_primer boolean,
    xylene_used       boolean,
    notes             text
);

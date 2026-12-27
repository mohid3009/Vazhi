-- Run by the owner at every start. Everything here must be safe to run twice.
CREATE TABLE IF NOT EXISTS users (
  id serial PRIMARY KEY, username text UNIQUE NOT NULL, full_name text NOT NULL DEFAULT '',
  role text NOT NULL CHECK (role IN ('IO', 'ADMIN')), password_hash text NOT NULL, active boolean NOT NULL DEFAULT true,
  created_at timestamp NOT NULL DEFAULT now());
ALTER TABLE users ADD COLUMN IF NOT EXISTS must_change boolean NOT NULL DEFAULT false;      -- someone else chose the password
ALTER TABLE users ADD COLUMN IF NOT EXISTS toured boolean NOT NULL DEFAULT false;      -- has seen or skipped the guided tour
CREATE TABLE IF NOT EXISTS settings (key text PRIMARY KEY, value text NOT NULL);
INSERT INTO settings VALUES ('lock_minutes', '30'), ('match_minutes', '30'), ('call_payment_minutes', '30'), ('follow_hours', '24'),
  ('rapid_percent', '80'), ('rapid_minutes', '60'), ('round_minimum', '10000'), ('ocr_percent', '95') ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS cases (
  id serial PRIMARY KEY, owner int NOT NULL REFERENCES users, crime_no text NOT NULL, incident_date date NOT NULL,
  station text NOT NULL, district text NOT NULL, description text NOT NULL DEFAULT '', folder text,
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
  created_at timestamp NOT NULL DEFAULT now(), last_activity timestamp NOT NULL DEFAULT now());

-- status: ready, needs OCR, to read, reading, check, unsupported, duplicate, queued, importing, imported, failed
CREATE TABLE IF NOT EXISTS source_files (
  id serial PRIMARY KEY, case_id int NOT NULL REFERENCES cases, path text NOT NULL, name text NOT NULL, size bigint NOT NULL,
  sha256 text NOT NULL, read_at timestamp NOT NULL DEFAULT now(), kind text NOT NULL, record_type text NOT NULL,
  status text NOT NULL, reason text NOT NULL DEFAULT '', changed boolean NOT NULL DEFAULT false,
  rows_read int NOT NULL DEFAULT 0, rows_rejected int NOT NULL DEFAULT 0, warnings jsonb NOT NULL DEFAULT '[]',
  UNIQUE (case_id, path));

ALTER TABLE source_files ADD COLUMN IF NOT EXISTS ocr int;      -- percent sure on the worst page, only for papers read with OCR
-- Processed extract (OCR): what was read from each page of a scanned paper. turn: degrees the page had to be turned.
-- rows: [[{t: text, c: percent sure, b: box, was: text before the officer changed it, ok: looked at,
--   cut: a number that ran over two lines}]]
CREATE TABLE IF NOT EXISTS ocr_pages (
  id serial PRIMARY KEY, case_id int NOT NULL, file_id int NOT NULL REFERENCES source_files, page int NOT NULL, turn int NOT NULL DEFAULT 0,
  confidence int NOT NULL, checked boolean NOT NULL DEFAULT false, rows jsonb NOT NULL, UNIQUE (file_id, page));

CREATE TABLE IF NOT EXISTS calls (
  id bigserial PRIMARY KEY, case_id int NOT NULL, file_id int NOT NULL REFERENCES source_files, row_no int, page int,
  subject text NOT NULL, other text NOT NULL, other_kind text NOT NULL, direction text NOT NULL, at timestamp NOT NULL,
  duration int, call_type text, imei text, imsi text, cell_id text, tower text, forwarded_to text, raw text NOT NULL);
CREATE INDEX IF NOT EXISTS calls_subject ON calls (case_id, subject, at);
CREATE INDEX IF NOT EXISTS calls_other ON calls (case_id, other);
CREATE INDEX IF NOT EXISTS calls_file ON calls (file_id);

CREATE TABLE IF NOT EXISTS accounts (
  id serial PRIMARY KEY, case_id int NOT NULL, file_id int NOT NULL REFERENCES source_files, row_no int, page int,
  number text NOT NULL, bank text, holder text, phone text, starts date, ends date, raw text NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS transactions (
  id bigserial PRIMARY KEY, case_id int NOT NULL, file_id int NOT NULL REFERENCES source_files, row_no int, page int,
  seq int NOT NULL, account text NOT NULL, date date NOT NULL, time time, narration text NOT NULL, debit numeric, credit numeric,
  balance numeric, mode text, party text, party_account text, ref text, raw text NOT NULL);
CREATE INDEX IF NOT EXISTS transactions_account ON transactions (case_id, account, seq);
CREATE INDEX IF NOT EXISTS transactions_ref ON transactions (case_id, ref);

CREATE TABLE IF NOT EXISTS ip_sessions (
  id bigserial PRIMARY KEY, case_id int NOT NULL, file_id int NOT NULL REFERENCES source_files, row_no int, page int,
  subject text, src_ip text, src_port int, dst_ip text, dst_port int, public_ip text, public_port int,
  started timestamp NOT NULL, ended timestamp, bytes bigint, imei text, raw text NOT NULL);
CREATE TABLE IF NOT EXISTS subscribers (
  id serial PRIMARY KEY, case_id int NOT NULL, file_id int NOT NULL REFERENCES source_files, row_no int, page int,
  phone text NOT NULL, name text NOT NULL, relative text, dob text, address text, id_type text, id_number text, iccid text,
  imei text, activated text, operator text, circle text, raw text NOT NULL);
CREATE TABLE IF NOT EXISTS rejected_rows (
  id bigserial PRIMARY KEY, case_id int NOT NULL, file_id int NOT NULL REFERENCES source_files, row_no int, page int,
  raw text NOT NULL, reason text NOT NULL);

CREATE TABLE IF NOT EXISTS messages (
  id bigserial PRIMARY KEY, case_id int NOT NULL REFERENCES cases, user_id int NOT NULL REFERENCES users, at timestamp NOT NULL DEFAULT now(),
  role text NOT NULL, text text NOT NULL, label text, tool text, sources jsonb NOT NULL DEFAULT '[]', other jsonb);
ALTER TABLE messages ADD COLUMN IF NOT EXISTS other jsonb;
CREATE TABLE IF NOT EXISTS turns (
  id bigserial PRIMARY KEY, case_id int NOT NULL REFERENCES cases, user_id int NOT NULL REFERENCES users, turn jsonb NOT NULL);
-- What the officer asked before the last few questions, in short (app/ai/memory.py). "upto" is the last turn it covers.
CREATE TABLE IF NOT EXISTS chat_summaries (
  case_id int NOT NULL REFERENCES cases, user_id int NOT NULL REFERENCES users, upto bigint NOT NULL, summary jsonb NOT NULL, PRIMARY KEY (case_id, user_id));
CREATE TABLE IF NOT EXISTS templates (
  id serial PRIMARY KEY, owner int REFERENCES users, name text NOT NULL, kind text NOT NULL CHECK (kind IN ('report', 'letter', 'email')),
  lang text NOT NULL, filename text NOT NULL, content bytea NOT NULL, created_at timestamp NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS documents (
  id serial PRIMARY KEY, case_id int NOT NULL REFERENCES cases, title text NOT NULL, kind text NOT NULL, version int NOT NULL,
  format text NOT NULL, path text NOT NULL, sha256 text NOT NULL, author int NOT NULL REFERENCES users, at timestamp NOT NULL DEFAULT now(),
  UNIQUE (case_id, title, format, version));
CREATE TABLE IF NOT EXISTS audit_log (
  id bigserial PRIMARY KEY, at timestamp NOT NULL DEFAULT now(), username text NOT NULL, computer text NOT NULL,
  action text NOT NULL, case_id int, files text NOT NULL DEFAULT '', model text NOT NULL DEFAULT '');

-- Two files can hold the same call or payment. Count it once. Repeats inside one file are real, so they are numbered and kept.
CREATE OR REPLACE VIEW call AS
  SELECT DISTINCT ON (case_id, subject, other, at, duration, direction, call_type, nth) *
  FROM (SELECT *, row_number() OVER (PARTITION BY case_id, subject, other, at, duration, direction, call_type, file_id ORDER BY id) AS nth FROM calls) c
  ORDER BY case_id, subject, other, at, duration, direction, call_type, nth, id;
CREATE OR REPLACE VIEW tx AS
  SELECT DISTINCT ON (case_id, account, date, time, debit, credit, balance, narration, ref, nth) *
  FROM (SELECT *, row_number() OVER (PARTITION BY case_id, account, date, time, debit, credit, balance, narration, ref, file_id ORDER BY id) AS nth FROM transactions) t
  ORDER BY case_id, account, date, time, debit, credit, balance, narration, ref, nth, id;

-- Every phone, handset, account, IP and name with the row it came from. Powers links between cases.
CREATE OR REPLACE VIEW identifiers AS
  SELECT case_id, 'phone' AS kind, subject AS value, file_id, row_no, page, raw FROM calls
  UNION ALL SELECT case_id, 'phone', other, file_id, row_no, page, raw FROM calls WHERE other_kind = 'phone'
  UNION ALL SELECT case_id, 'imei', left(imei, 14), file_id, row_no, page, raw FROM calls WHERE imei IS NOT NULL
  UNION ALL SELECT case_id, 'phone', phone, file_id, row_no, page, raw FROM subscribers
  UNION ALL SELECT case_id, 'name', upper(name), file_id, row_no, page, raw FROM subscribers
  UNION ALL SELECT case_id, 'imei', left(imei, 14), file_id, row_no, page, raw FROM subscribers WHERE imei IS NOT NULL
  UNION ALL SELECT case_id, 'account', number, file_id, row_no, page, raw FROM accounts
  UNION ALL SELECT case_id, 'phone', phone, file_id, row_no, page, raw FROM accounts WHERE phone IS NOT NULL
  UNION ALL SELECT case_id, 'name', upper(holder), file_id, row_no, page, raw FROM accounts WHERE holder IS NOT NULL
  UNION ALL SELECT case_id, 'account', party_account, file_id, row_no, page, raw FROM transactions WHERE party_account ~ '^\d+$'
  UNION ALL SELECT case_id, 'phone', subject, file_id, row_no, page, raw FROM ip_sessions WHERE subject IS NOT NULL
  UNION ALL SELECT case_id, 'name', regexp_replace(upper(btrim(party)), '\s+', ' ', 'g'), file_id, row_no, page, raw FROM transactions
    WHERE party IS NOT NULL AND coalesce(mode, '') NOT IN ('ATM', 'CASH', 'CHEQUE', 'CHARGES', 'INTEREST')
  UNION ALL SELECT case_id, 'imei', left(imei, 14), file_id, row_no, page, raw FROM ip_sessions WHERE imei IS NOT NULL
  -- A private address means nothing outside its own network.
  UNION ALL SELECT case_id, 'ip', src_ip, file_id, row_no, page, raw FROM ip_sessions WHERE public_ip IS NULL AND src_ip IS NOT NULL
    AND NOT src_ip::inet <<= ANY (ARRAY['10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '100.64.0.0/10', 'fc00::/7', 'fe80::/10']::inet[])
  UNION ALL SELECT case_id, 'ip', public_ip, file_id, row_no, page, raw FROM ip_sessions WHERE public_ip IS NOT NULL
  UNION ALL SELECT case_id, 'ip', dst_ip, file_id, row_no, page, raw FROM ip_sessions WHERE dst_ip IS NOT NULL;

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO app;
REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM app;
CREATE OR REPLACE FUNCTION audit_is_append_only() RETURNS trigger LANGUAGE plpgsql AS
  $$ BEGIN RAISE EXCEPTION 'the audit log cannot be changed'; END $$;
CREATE OR REPLACE TRIGGER audit_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_log
  FOR EACH STATEMENT EXECUTE FUNCTION audit_is_append_only();

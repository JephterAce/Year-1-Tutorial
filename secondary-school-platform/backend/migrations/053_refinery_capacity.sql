-- Refinery 100%-capacity process (Emmanuel approved 2027-01-02):
-- multi-app bundles, checklist, reminders/summaries queue, certificate
-- proof tracking, locked Pro reserve + receipt reimbursement queue.
CREATE TABLE IF NOT EXISTS refinery_enrollments(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID NOT NULL REFERENCES students(id),
 skill TEXT NOT NULL CHECK(skill IN('graphic-design','data-analysis',
   'video-editing','virtual-assistance','ai-automation')),
 plan TEXT NOT NULL CHECK(plan IN('basic','advanced','pro')),
 payment_ref TEXT NOT NULL UNIQUE,
 amount_kobo BIGINT NOT NULL, fee_kobo BIGINT NOT NULL DEFAULT 0,
 reserve_kobo BIGINT NOT NULL DEFAULT 0, gain_kobo BIGINT NOT NULL DEFAULT 0,
 specialisation TEXT, last_active_at TIMESTAMPTZ,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS refinery_enrollments_student_idx
 ON refinery_enrollments(student_id, created_at);

CREATE TABLE IF NOT EXISTS refinery_checklist(
 enrollment_id UUID NOT NULL REFERENCES refinery_enrollments(id) ON DELETE CASCADE,
 item_key TEXT NOT NULL, label TEXT NOT NULL, done_at TIMESTAMPTZ,
 PRIMARY KEY(enrollment_id, item_key));

CREATE TABLE IF NOT EXISTS refinery_reminders(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 enrollment_id UUID NOT NULL REFERENCES refinery_enrollments(id) ON DELETE CASCADE,
 kind TEXT NOT NULL, due_at TIMESTAMPTZ NOT NULL,
 status TEXT NOT NULL DEFAULT 'queued'
  CHECK(status IN('queued','queued_email','sent','skipped_active')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 UNIQUE(enrollment_id, kind));

CREATE TABLE IF NOT EXISTS refinery_helps(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID NOT NULL REFERENCES students(id),
 to_email TEXT NOT NULL, kind TEXT NOT NULL,
 subject TEXT NOT NULL, body TEXT NOT NULL,
 dedupe_key TEXT NOT NULL UNIQUE,
 status TEXT NOT NULL DEFAULT 'queued'
  CHECK(status IN('queued','sent','failed')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), sent_at TIMESTAMPTZ);

CREATE TABLE IF NOT EXISTS refinery_proofs(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID NOT NULL REFERENCES students(id),
 skill TEXT NOT NULL, provider TEXT NOT NULL, url TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN('auto_verified','needs_review','rejected')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS refinery_receipts(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 enrollment_id UUID NOT NULL UNIQUE REFERENCES refinery_enrollments(id),
 student_id UUID NOT NULL REFERENCES students(id),
 course_url TEXT, amount_kobo BIGINT NOT NULL DEFAULT 0,
 receipt_hash TEXT NOT NULL,
 status TEXT NOT NULL
  CHECK(status IN('auto_approved','needs_review','rejected','paid')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE UNIQUE INDEX IF NOT EXISTS refinery_receipts_hash_idx
 ON refinery_receipts(receipt_hash) WHERE status<>'rejected';

CREATE TABLE IF NOT EXISTS refinery_price_checks(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 skill TEXT NOT NULL, price_usd_cents INTEGER NOT NULL,
 inside_cap BOOLEAN NOT NULL, source TEXT NOT NULL DEFAULT 'manual',
 checked_at TIMESTAMPTZ NOT NULL DEFAULT now());

DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='learnwise_app') THEN
 GRANT SELECT,INSERT,UPDATE,DELETE ON refinery_enrollments,
  refinery_checklist, refinery_reminders, refinery_helps, refinery_proofs,
  refinery_receipts, refinery_price_checks TO learnwise_app;
END IF; END $$;

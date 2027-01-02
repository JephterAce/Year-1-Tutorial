-- Advanced bundle features: study partners, exam plans, and 7-day
-- per-service / bundle entitlements. Each service (study_partners,
-- exam_plan, jamb_test, waec_test) is NGN 2,000/week; the all_access
-- bundle covering all four is NGN 4,000/week (assumption, owner review;
-- prices enforced in backend/advanced.py, payment fulfilment grants via
-- grant_bundle(..., service_code=...)).
-- Partner encouragement is preset messages only: partner_messages stores a
-- message_id from a fixed list, never free text between students.
-- Grants are idempotent per service:
-- UNIQUE(student_id, source, source_ref, service_code) makes replaying a
-- payment webhook or credit redemption safe while letting one source_ref
-- grant different services separately. Grants stack per service (a new
-- grant starts when existing coverage of that service ends).
CREATE TABLE IF NOT EXISTS student_subjects (
  student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  subject_slug TEXT NOT NULL CHECK (subject_slug IN (
    'english-language','general-mathematics','further-mathematics',
    'biology','chemistry','physics')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (student_id, subject_slug)
);
CREATE INDEX IF NOT EXISTS student_subjects_subject_idx
  ON student_subjects(subject_slug, student_id);

-- One row per pair of students, whatever the direction/status: the unique
-- pair index below makes duplicate or crossed requests impossible.
CREATE TABLE IF NOT EXISTS study_partner_requests (
  id UUID PRIMARY KEY,
  requester_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  addressee_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','accepted','declined','removed')),
  weekly_tests_target INTEGER NOT NULL DEFAULT 3
    CHECK (weekly_tests_target BETWEEN 1 AND 21),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  responded_at TIMESTAMPTZ,
  CHECK (requester_id <> addressee_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS study_partner_requests_pair_idx
  ON study_partner_requests (
    LEAST(requester_id, addressee_id),
    GREATEST(requester_id, addressee_id));
CREATE INDEX IF NOT EXISTS study_partner_requests_addressee_idx
  ON study_partner_requests(addressee_id, status);
CREATE INDEX IF NOT EXISTS study_partner_requests_requester_idx
  ON study_partner_requests(requester_id, status);

CREATE TABLE IF NOT EXISTS partner_messages (
  id UUID PRIMARY KEY,
  request_id UUID NOT NULL
    REFERENCES study_partner_requests(id) ON DELETE CASCADE,
  sender_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  recipient_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  message_id TEXT NOT NULL CHECK (message_id IN (
    'keep_going','great_work','study_today','practice_time',
    'proud_of_you','dont_give_up','exam_ready','well_done')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (sender_id <> recipient_id)
);
CREATE INDEX IF NOT EXISTS partner_messages_recipient_idx
  ON partner_messages(recipient_id, created_at DESC);
CREATE INDEX IF NOT EXISTS partner_messages_sender_idx
  ON partner_messages(sender_id, created_at DESC);

CREATE TABLE IF NOT EXISTS student_exam_plans (
  student_id UUID PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
  jamb_date DATE,
  waec_date DATE,
  subjects JSONB NOT NULL DEFAULT '[]'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (jamb_date IS NOT NULL OR waec_date IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS bundle_entitlements (
  id UUID PRIMARY KEY,
  student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  source TEXT NOT NULL,
  source_ref TEXT NOT NULL,
  -- Which unlock this row grants; 'all_access' covers every service.
  service_code TEXT NOT NULL DEFAULT 'all_access'
    CHECK (service_code IN (
      'study_partners','exam_plan','jamb_test','waec_test','all_access')),
  starts_at TIMESTAMPTZ NOT NULL,
  expires_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (expires_at > starts_at),
  UNIQUE (student_id, source, source_ref, service_code)
);
CREATE INDEX IF NOT EXISTS bundle_entitlements_student_idx
  ON bundle_entitlements(student_id, expires_at DESC);
CREATE INDEX IF NOT EXISTS bundle_entitlements_service_idx
  ON bundle_entitlements(student_id, service_code, expires_at DESC);

-- Service/bundle purchases are not tied to a single topic: allow payment
-- rows with a product_code (e.g. 'bundle_7day' for all_access,
-- 'jamb_test_7day' for one service) and no topic_id. Guarded so the
-- migration is safe where payment_transactions does not exist (yet) or has
-- already been altered. Existing rows keep product_code NULL (= topic).
DO $$
BEGIN
  IF to_regclass('public.payment_transactions') IS NOT NULL THEN
    ALTER TABLE payment_transactions
      ADD COLUMN IF NOT EXISTS product_code TEXT;
    IF EXISTS (
      SELECT 1 FROM information_schema.columns
      WHERE table_schema = 'public'
        AND table_name = 'payment_transactions'
        AND column_name = 'topic_id'
    ) THEN
      ALTER TABLE payment_transactions
        ALTER COLUMN topic_id DROP NOT NULL;
    END IF;
    CREATE INDEX IF NOT EXISTS payment_transactions_product_idx
      ON payment_transactions(product_code, student_id);
  END IF;
END $$;

DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'learnwise_app') THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON student_subjects,
      study_partner_requests, partner_messages, student_exam_plans,
      bundle_entitlements TO learnwise_app;
    IF to_regclass('public.payment_transactions') IS NOT NULL THEN
      GRANT SELECT, INSERT, UPDATE ON payment_transactions TO learnwise_app;
    END IF;
  END IF;
END $$;

-- Guardian consent for 13-17 students (Gate 2 free route, plan section 3).
-- Apply after 022_synthetic_qa_source_kind.sql. Registration and the guardian
-- flow stay disabled by feature flag until the owner approves a pilot; this
-- migration only adds storage. Age is minimised to birth month/year + band;
-- no full date of birth is stored. Guardian tokens are SHA-256 hashes only.

ALTER TABLE students
  ADD COLUMN IF NOT EXISTS birth_year_month TEXT,
  ADD COLUMN IF NOT EXISTS age_band TEXT,
  ADD COLUMN IF NOT EXISTS guardian_name TEXT,
  ADD COLUMN IF NOT EXISTS guardian_relationship TEXT,
  -- guardian_email already exists in the baseline schema; keep this idempotent.
  ADD COLUMN IF NOT EXISTS guardian_email TEXT,
  ADD COLUMN IF NOT EXISTS guardian_consent_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS guardian_consent_method TEXT,
  ADD COLUMN IF NOT EXISTS guardian_notice_version TEXT;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'students_birth_year_month_format'
      AND conrelid = 'students'::regclass
  ) THEN
    ALTER TABLE students
      ADD CONSTRAINT students_birth_year_month_format
      CHECK (birth_year_month IS NULL
             OR birth_year_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$');
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'students_age_band_check'
      AND conrelid = 'students'::regclass
  ) THEN
    ALTER TABLE students
      ADD CONSTRAINT students_age_band_check
      CHECK (age_band IS NULL OR age_band IN ('under_13','13_17','18_plus'));
  END IF;
END $$;

-- Minors wait in pending_guardian until a guardian grants consent; email
-- verification alone must never activate them.
ALTER TABLE students DROP CONSTRAINT IF EXISTS students_account_status_check;
ALTER TABLE students
  ADD CONSTRAINT students_account_status_check
  CHECK (account_status IN ('pending','pending_guardian','active','suspended','closed'));

ALTER TABLE students DROP CONSTRAINT IF EXISTS students_guardian_consent_status_check;
ALTER TABLE students
  ADD CONSTRAINT students_guardian_consent_status_check
  CHECK (guardian_consent_status IN
    ('not_assessed','not_required','pending','granted','denied','withdrawn'));

-- Guardian decision and withdrawal links are one-time hashed tokens, bound to
-- the student row exactly like verification/reset tokens.
ALTER TABLE identity_tokens DROP CONSTRAINT IF EXISTS identity_tokens_purpose_check;
ALTER TABLE identity_tokens
  ADD CONSTRAINT identity_tokens_purpose_check
  CHECK (purpose IN (
    'verify_email',
    'verify_qa_email',
    'reset_student_password',
    'reset_admin_password',
    'guardian_consent',
    'guardian_withdraw'
  ));

ALTER TABLE identity_tokens DROP CONSTRAINT IF EXISTS identity_tokens_check;
ALTER TABLE identity_tokens DROP CONSTRAINT IF EXISTS identity_tokens_identity_pair_check;
ALTER TABLE identity_tokens
  ADD CONSTRAINT identity_tokens_identity_pair_check
  CHECK (
    (student_id IS NOT NULL AND admin_user_id IS NULL
      AND purpose IN ('verify_email','verify_qa_email','reset_student_password',
                      'guardian_consent','guardian_withdraw'))
    OR
    (student_id IS NULL AND admin_user_id IS NOT NULL
      AND purpose = 'reset_admin_password')
  );

-- Pending-guardian expiry sweep (14-day anonymisation) and guardian lookup.
CREATE INDEX IF NOT EXISTS students_pending_guardian_expiry_idx
  ON students(created_at)
  WHERE account_status = 'pending_guardian';

CREATE INDEX IF NOT EXISTS students_guardian_email_lookup_idx
  ON students(lower(guardian_email))
  WHERE guardian_email IS NOT NULL;

-- Pilot cap count (non-synthetic, not closed) stays cheap at pilot scale.
CREATE INDEX IF NOT EXISTS students_pilot_cap_idx
  ON students(is_synthetic_qa, account_status)
  WHERE is_synthetic_qa = false;

-- Registration/profile collection (owner request 2026-12-24): full name,
-- gender (male/female/prefer_not_say), date of birth and/or declared age,
-- school, optional phone, optional parent email, and the help-bot avatar
-- auto-assigned from gender from the existing 10 male / 10 female faces.
-- Email and class_level already exist on students. Apply after
-- 040_help_bot_avatar_choice.sql (parallel help-bot picker task; this
-- file is standalone if 040 has not landed, and reconciles its
-- school/phone/help_bot_avatar_gender/index columns when it has).
--
-- DB APPLY NEEDED: this must be run by the database owner (e.g. Neon
-- owner role). The staging app role (learnwise_app) may lack CREATE/ALTER
-- on students, so the staging migration runner can fail with
-- db_permission_denied until an owner applies this file. Application code
-- is pre-migration tolerant (information_schema column checks): core
-- registration/profile keep working, new fields are stored once these
-- columns exist, and responses flag registration_profile_stored=false /
-- profile_migration_pending=true until then.

ALTER TABLE students
  ADD COLUMN IF NOT EXISTS full_name TEXT,
  ADD COLUMN IF NOT EXISTS gender TEXT,
  ADD COLUMN IF NOT EXISTS date_of_birth DATE,
  ADD COLUMN IF NOT EXISTS declared_age_years SMALLINT,
  ADD COLUMN IF NOT EXISTS school_name TEXT,
  ADD COLUMN IF NOT EXISTS phone_number TEXT,
  ADD COLUMN IF NOT EXISTS parent_email TEXT,
  ADD COLUMN IF NOT EXISTS help_bot_avatar TEXT,
  ADD COLUMN IF NOT EXISTS help_bot_avatar_gender TEXT,
  ADD COLUMN IF NOT EXISTS help_bot_avatar_index INTEGER,
  -- Alias columns used by the parallel help-bot/export work; kept in sync
  -- by registration/profile code.
  ADD COLUMN IF NOT EXISTS school TEXT,
  ADD COLUMN IF NOT EXISTS phone TEXT;

DO $$
BEGIN
  -- Canonical value is prefer_not_say (owner spec); prefer_not_to_say is
  -- also accepted for rows written against migration 040's spelling.
  ALTER TABLE students DROP CONSTRAINT IF EXISTS students_gender_check;
  ALTER TABLE students ADD CONSTRAINT students_gender_check
    CHECK (gender IS NULL
           OR gender IN ('male','female','prefer_not_say','prefer_not_to_say'));
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                 WHERE conname = 'students_declared_age_years_check'
                   AND conrelid = 'students'::regclass) THEN
    ALTER TABLE students ADD CONSTRAINT students_declared_age_years_check
      CHECK (declared_age_years IS NULL
             OR declared_age_years BETWEEN 5 AND 99);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                 WHERE conname = 'students_date_of_birth_check'
                   AND conrelid = 'students'::regclass) THEN
    ALTER TABLE students ADD CONSTRAINT students_date_of_birth_check
      CHECK (date_of_birth IS NULL OR date_of_birth >= DATE '1900-01-01');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                 WHERE conname = 'students_full_name_length_check'
                   AND conrelid = 'students'::regclass) THEN
    ALTER TABLE students ADD CONSTRAINT students_full_name_length_check
      CHECK (full_name IS NULL OR char_length(full_name) BETWEEN 2 AND 120);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                 WHERE conname = 'students_school_name_length_check'
                   AND conrelid = 'students'::regclass) THEN
    ALTER TABLE students ADD CONSTRAINT students_school_name_length_check
      CHECK (school_name IS NULL OR char_length(school_name) BETWEEN 2 AND 160);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                 WHERE conname = 'students_phone_number_check'
                   AND conrelid = 'students'::regclass) THEN
    ALTER TABLE students ADD CONSTRAINT students_phone_number_check
      CHECK (phone_number IS NULL OR phone_number ~ '^\+?[0-9]{7,15}$');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                 WHERE conname = 'students_help_bot_avatar_check'
                   AND conrelid = 'students'::regclass) THEN
    ALTER TABLE students ADD CONSTRAINT students_help_bot_avatar_check
      CHECK (help_bot_avatar IS NULL
             OR help_bot_avatar ~ '^(male|female)-([1-9]|10)$');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                 WHERE conname = 'students_help_bot_avatar_gender_check'
                   AND conrelid = 'students'::regclass) THEN
    ALTER TABLE students ADD CONSTRAINT students_help_bot_avatar_gender_check
      CHECK (help_bot_avatar_gender IS NULL
             OR help_bot_avatar_gender IN ('male','female'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                 WHERE conname = 'students_help_bot_avatar_index_check'
                   AND conrelid = 'students'::regclass) THEN
    ALTER TABLE students ADD CONSTRAINT students_help_bot_avatar_index_check
      CHECK (help_bot_avatar_index IS NULL
             OR help_bot_avatar_index BETWEEN 1 AND 10);
  END IF;
END $$;

-- Backfill what is already known; gender/DOB/school stay NULL for legacy
-- rows until the student completes their profile (no guessing).
UPDATE students SET full_name = display_name WHERE full_name IS NULL;
UPDATE students SET parent_email = guardian_email
 WHERE parent_email IS NULL AND guardian_email IS NOT NULL;
UPDATE students SET school_name = school
 WHERE school_name IS NULL AND school IS NOT NULL;
UPDATE students SET phone_number = phone
 WHERE phone_number IS NULL AND phone IS NOT NULL;
UPDATE students SET school = school_name
 WHERE school IS NULL AND school_name IS NOT NULL;
UPDATE students SET phone = phone_number
 WHERE phone IS NULL AND phone_number IS NOT NULL;
UPDATE students
   SET help_bot_avatar = help_bot_avatar_gender || '-' || help_bot_avatar_index
 WHERE help_bot_avatar IS NULL
   AND help_bot_avatar_gender IS NOT NULL
   AND help_bot_avatar_index IS NOT NULL;
UPDATE students
   SET help_bot_avatar_gender = split_part(help_bot_avatar, '-', 1),
       help_bot_avatar_index = split_part(help_bot_avatar, '-', 2)::INTEGER
 WHERE help_bot_avatar IS NOT NULL
   AND (help_bot_avatar_gender IS NULL OR help_bot_avatar_index IS NULL);

CREATE INDEX IF NOT EXISTS students_parent_email_lookup_idx
  ON students(lower(parent_email))
  WHERE parent_email IS NOT NULL;

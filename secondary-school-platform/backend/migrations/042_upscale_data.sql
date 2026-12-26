-- Upscale data plan (Emmanuel approved 2026-12-24): collect less at
-- signup, learn more from usage. Optional profile fields + behaviour
-- events. Apply after 041_*. DB APPLY NEEDED by owner (app role may
-- lack ALTER/CREATE); code is pre-migration tolerant.
ALTER TABLE students
  ADD COLUMN IF NOT EXISTS state TEXT,
  ADD COLUMN IF NOT EXISTS weak_subjects TEXT[],
  ADD COLUMN IF NOT EXISTS target_exam TEXT,
  ADD COLUMN IF NOT EXISTS target_exam_year SMALLINT,
  ADD COLUMN IF NOT EXISTS referral_source TEXT;

CREATE TABLE IF NOT EXISTS student_behaviour_events (
  id UUID PRIMARY KEY,
  student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  event_type TEXT NOT NULL CHECK (event_type IN
    ('topic_opened','audio_played','video_opened','quiz_completed',
     'test_completed','suggestion_sent','page_view')),
  subject TEXT,
  topic_title TEXT,
  section TEXT,
  score_percent NUMERIC(5,2) CHECK (score_percent IS NULL
    OR score_percent BETWEEN 0 AND 100),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS student_behaviour_events_recent_idx
  ON student_behaviour_events(created_at DESC);
CREATE INDEX IF NOT EXISTS student_behaviour_events_student_idx
  ON student_behaviour_events(student_id, created_at DESC);
CREATE INDEX IF NOT EXISTS students_state_idx ON students(state);
CREATE INDEX IF NOT EXISTS students_target_exam_idx
  ON students(target_exam, target_exam_year);

DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='learnwise_app') THEN
    GRANT SELECT, INSERT ON student_behaviour_events TO learnwise_app;
  END IF;
END $$;

-- JAMB TEST / WAEC TEST centre + module after-test attempts.
-- Server-side deadline: the clock keeps running if the student leaves/logs out.
-- Questions themselves live in backend/exam_questions/*.json (original
-- practice) and backend/ai_drafted_lessons/*.json (module practice).
CREATE TABLE IF NOT EXISTS test_centre_attempts (
  id UUID PRIMARY KEY,
  student_id UUID REFERENCES students(id) ON DELETE SET NULL,
  kind TEXT NOT NULL CHECK (kind IN ('exam','module')),
  exam TEXT CHECK (exam IS NULL OR exam IN ('JAMB','WAEC')),
  subject_slug TEXT NOT NULL,
  class_level TEXT CHECK (class_level IS NULL OR class_level IN ('SS1','SS2','SS3')),
  year_style INTEGER,
  question_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
  answers JSONB NOT NULL DEFAULT '{}'::jsonb,
  violations INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'in_progress'
    CHECK (status IN ('in_progress','submitted','time_expired','ended_left_screen')),
  score INTEGER,
  total INTEGER NOT NULL,
  started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  deadline_at TIMESTAMPTZ NOT NULL,
  submitted_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS test_centre_attempts_student_idx
  ON test_centre_attempts(student_id, started_at DESC);
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'learnwise_app') THEN
    GRANT SELECT, INSERT, UPDATE ON test_centre_attempts TO learnwise_app;
  END IF;
END $$;

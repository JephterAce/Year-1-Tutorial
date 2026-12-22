-- Gamification ("fun") backend: XP ledger, daily activity/streaks,
-- leaderboard opt-in, daily challenge, 1v1 async battles, referrals,
-- and configurable WAEC/JAMB countdown dates.
-- XP is an append-only ledger: UNIQUE(student_id, source, source_ref)
-- makes every award idempotent (e.g. re-syncing test_centre_attempts
-- can never double-award). Badges/levels/streaks are computed, not stored.
-- Leaderboard identity is privacy-safe by default: students appear as
-- initials unless leaderboard_opt_in is true (then display name only;
-- never email, photo, or any other profile field).
CREATE TABLE IF NOT EXISTS gamification_profiles (
  student_id UUID PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
  leaderboard_opt_in BOOLEAN NOT NULL DEFAULT false,
  referral_code TEXT NOT NULL UNIQUE,
  referred_by UUID REFERENCES students(id) ON DELETE SET NULL,
  referral_claimed_at TIMESTAMPTZ,
  free_week_credits INTEGER NOT NULL DEFAULT 0 CHECK (free_week_credits >= 0),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS xp_events (
  id UUID PRIMARY KEY,
  student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  source TEXT NOT NULL CHECK (source IN
    ('test_centre','daily_challenge','battle','daily_activity','referral')),
  source_ref TEXT NOT NULL,
  xp INTEGER NOT NULL CHECK (xp >= 0),
  activity_date DATE NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (student_id, source, source_ref)
);
CREATE INDEX IF NOT EXISTS xp_events_student_idx ON xp_events(student_id);
CREATE TABLE IF NOT EXISTS daily_activity (
  student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  activity_date DATE NOT NULL,
  xp_earned INTEGER NOT NULL DEFAULT 0 CHECK (xp_earned >= 0),
  events INTEGER NOT NULL DEFAULT 0 CHECK (events >= 0),
  PRIMARY KEY (student_id, activity_date)
);
CREATE TABLE IF NOT EXISTS daily_challenge_attempts (
  id UUID PRIMARY KEY,
  student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  challenge_date DATE NOT NULL,
  question_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
  answers JSONB NOT NULL DEFAULT '{}'::jsonb,
  status TEXT NOT NULL DEFAULT 'in_progress'
    CHECK (status IN ('in_progress','submitted')),
  score INTEGER,
  total INTEGER NOT NULL,
  xp_awarded INTEGER NOT NULL DEFAULT 0,
  started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  submitted_at TIMESTAMPTZ,
  UNIQUE (student_id, challenge_date)
);
CREATE TABLE IF NOT EXISTS battles (
  id UUID PRIMARY KEY,
  code TEXT NOT NULL UNIQUE,
  creator_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  opponent_id UUID REFERENCES students(id) ON DELETE CASCADE,
  exam TEXT CHECK (exam IS NULL OR exam IN ('JAMB','WAEC')),
  subject_slug TEXT,
  question_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
  creator_answers JSONB,
  opponent_answers JSONB,
  creator_score INTEGER,
  opponent_score INTEGER,
  total INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'waiting'
    CHECK (status IN ('waiting','active','finished','expired')),
  winner_id UUID REFERENCES students(id) ON DELETE SET NULL,
  is_draw BOOLEAN NOT NULL DEFAULT false,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at TIMESTAMPTZ NOT NULL,
  finished_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS battles_creator_idx ON battles(creator_id, created_at DESC);
CREATE INDEX IF NOT EXISTS battles_opponent_idx ON battles(opponent_id, created_at DESC);
-- Admin-configurable countdown targets. Seeded rows are ESTIMATES only
-- (typical UTME/WASSCE season); set the official date here or via the
-- JAMB_EXAM_DATE / WAEC_EXAM_DATE environment variables (env wins).
CREATE TABLE IF NOT EXISTS exam_countdown_config (
  exam TEXT PRIMARY KEY CHECK (exam IN ('JAMB','WAEC')),
  exam_date DATE NOT NULL,
  label TEXT NOT NULL DEFAULT 'Estimated date - official date to be confirmed',
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO exam_countdown_config (exam, exam_date) VALUES
  ('JAMB', DATE '2027-04-15'),
  ('WAEC', DATE '2027-05-04')
ON CONFLICT (exam) DO NOTHING;
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'learnwise_app') THEN
    GRANT SELECT, INSERT, UPDATE ON gamification_profiles, xp_events,
      daily_activity, daily_challenge_attempts, battles,
      exam_countdown_config TO learnwise_app;
  END IF;
END $$;

CREATE TABLE IF NOT EXISTS student_suggestions(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 category TEXT NOT NULL CHECK(category IN('course','topic','practical','exam','feature','other')),
 section TEXT NOT NULL DEFAULT 'other',
 class_level TEXT, subject TEXT,
 title TEXT NOT NULL CHECK(char_length(title) BETWEEN 3 AND 140),
 details TEXT, context_url TEXT,
 status TEXT NOT NULL DEFAULT 'new' CHECK(status IN('new','reviewed','planned','done','declined')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS student_suggestions_recent_idx ON student_suggestions(created_at DESC);
CREATE INDEX IF NOT EXISTS student_suggestions_rank_idx ON student_suggestions(category,subject,class_level);
DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='learnwise_app') THEN
 GRANT SELECT,INSERT,UPDATE ON student_suggestions TO learnwise_app; END IF; END $$;

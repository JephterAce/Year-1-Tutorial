-- Latest School Updates: daily exam/school news, tips, deadlines.
-- Deadlines require an official source URL (enforced in app + here).
CREATE TABLE IF NOT EXISTS school_updates(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 category TEXT NOT NULL DEFAULT 'general'
   CHECK(category IN('jamb','waec','neco','bece','nabteb','gce',
     'post_utme','school_news','tips','deadlines','general')),
 title TEXT NOT NULL CHECK(char_length(title) BETWEEN 3 AND 160),
 body TEXT NOT NULL CHECK(char_length(body) BETWEEN 3 AND 3000),
 source_name TEXT, source_url TEXT,
 deadline_date DATE,
 pinned BOOLEAN NOT NULL DEFAULT false,
 status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN('draft','published')),
 published_at TIMESTAMPTZ,
 created_by_admin_id UUID,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 CHECK(deadline_date IS NULL OR source_url IS NOT NULL));
CREATE INDEX IF NOT EXISTS school_updates_published_idx
 ON school_updates(status, pinned DESC, published_at DESC);
CREATE INDEX IF NOT EXISTS school_updates_deadline_idx
 ON school_updates(deadline_date) WHERE deadline_date IS NOT NULL;
DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='learnwise_app') THEN
 GRANT SELECT,INSERT,UPDATE,DELETE ON school_updates TO learnwise_app;
END IF; END $$;

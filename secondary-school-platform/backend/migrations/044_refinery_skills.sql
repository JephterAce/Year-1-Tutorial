-- Refinery soft tech skills (student section) + free Fun Zone tasting.
-- Student Refinery is separate from admin REFINERY (/admin/refinery).
-- Apply on staging Neon branch at 1 Jan restore, after 043.
CREATE TABLE IF NOT EXISTS refinery_entitlements(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID NOT NULL REFERENCES students(id),
 skill TEXT CHECK(skill IS NULL OR skill IN('graphic-design','data-analysis',
   'video-editing','virtual-assistance','ai-automation')),
 plan TEXT NOT NULL CHECK(plan IN('basic','advanced','pro')),
 source TEXT NOT NULL DEFAULT 'paystack',
 source_ref TEXT,
 starts_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 expires_at TIMESTAMPTZ, -- NULL = lifetime
 revoked_at TIMESTAMPTZ,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 CHECK(skill IS NOT NULL),
 CHECK(expires_at IS NULL)); -- one-time level paths, no expiry
CREATE UNIQUE INDEX IF NOT EXISTS refinery_entitlements_source_ref_idx
 ON refinery_entitlements(source_ref) WHERE source_ref IS NOT NULL;
CREATE INDEX IF NOT EXISTS refinery_entitlements_student_idx
 ON refinery_entitlements(student_id, expires_at);

CREATE TABLE IF NOT EXISTS refinery_progress(
 student_id UUID NOT NULL REFERENCES students(id),
 lesson_id TEXT NOT NULL CHECK(char_length(lesson_id) BETWEEN 5 AND 80),
 completed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(student_id, lesson_id));

CREATE TABLE IF NOT EXISTS refinery_certificates(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID NOT NULL REFERENCES students(id),
 skill TEXT NOT NULL CHECK(skill IN('graphic-design','data-analysis',
   'video-editing','virtual-assistance','ai-automation')),
 level TEXT NOT NULL DEFAULT 'pro' CHECK(level IN('advanced','pro')),
 certificate_code TEXT NOT NULL UNIQUE,
 issued_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 UNIQUE(student_id, skill, level));

-- Emmanuel's curated course links, added later in REFINERY admin.
CREATE TABLE IF NOT EXISTS refinery_curated_links(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 skill TEXT NOT NULL CHECK(skill IN('graphic-design','data-analysis',
   'video-editing','virtual-assistance','ai-automation')),
 level TEXT NOT NULL DEFAULT 'basic'
   CHECK(level IN('basic','advanced','pro')),
 title TEXT NOT NULL CHECK(char_length(title) BETWEEN 3 AND 160),
 provider TEXT NOT NULL CHECK(char_length(provider) BETWEEN 2 AND 80),
 url TEXT NOT NULL CHECK(url LIKE 'https://%'),
 sort_order INTEGER NOT NULL DEFAULT 0,
 is_active BOOLEAN NOT NULL DEFAULT true,
 created_by_admin_id UUID,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now());

-- Free Fun Zone tasting anti-abuse: one row per student per day.
CREATE TABLE IF NOT EXISTS fun_tasting_usage(
 student_id UUID NOT NULL REFERENCES students(id),
 usage_date DATE NOT NULL DEFAULT CURRENT_DATE,
 quiz_questions INTEGER NOT NULL DEFAULT 0 CHECK(quiz_questions BETWEEN 0 AND 5),
 battles INTEGER NOT NULL DEFAULT 0 CHECK(battles BETWEEN 0 AND 1),
 PRIMARY KEY(student_id, usage_date));

DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='learnwise_app') THEN
 GRANT SELECT,INSERT,UPDATE,DELETE ON refinery_entitlements,
   refinery_progress, refinery_certificates, refinery_curated_links,
   fun_tasting_usage TO learnwise_app;
END IF; END $$;

-- Think Tank certificate automated to student's site email (queued;
-- sent by existing Brevo sender worker when live, never faked).
CREATE TABLE IF NOT EXISTS refinery_certificate_emails(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID NOT NULL REFERENCES students(id),
 skill TEXT NOT NULL, level TEXT NOT NULL CHECK(level IN('advanced','pro')),
 certificate_code TEXT NOT NULL UNIQUE,
 to_email TEXT NOT NULL, subject TEXT NOT NULL, html_body TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'queued'
   CHECK(status IN('queued','sent','failed')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), sent_at TIMESTAMPTZ);

-- Moderated Refinery community + Ask Emmanuel. No private DM table by
-- design: students talk in the open room or to Emmanuel, safeguarding.
CREATE TABLE IF NOT EXISTS refinery_community_posts(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID REFERENCES students(id),
 kind TEXT NOT NULL DEFAULT 'community'
   CHECK(kind IN('community','ask_emmanuel')),
 body TEXT NOT NULL CHECK(char_length(body) BETWEEN 2 AND 1000),
 status TEXT NOT NULL DEFAULT 'visible'
   CHECK(status IN('visible','hidden')),
 is_emmanuel_reply BOOLEAN NOT NULL DEFAULT false,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS refinery_community_visible_idx
 ON refinery_community_posts(status, created_at DESC);

DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='learnwise_app') THEN
 GRANT SELECT,INSERT,UPDATE,DELETE ON refinery_certificate_emails,
   refinery_community_posts TO learnwise_app;
END IF; END $$;

-- Refinery community for Advanced + Pro, moderator bot, curated tier split.
-- Apply after 044 at 1 Jan restore. Community is NOT for Basic/free.
-- Curated links: level is the minimum tier that sees the link:
--   advanced = a few links, Advanced and Pro see them
--   pro      = everything, Pro bonus only
--   basic    = Basic path links (no certificate courses)

-- Community posts: moderator bot replies, pins, Emmanuel answers.
ALTER TABLE refinery_community_posts
 ADD COLUMN IF NOT EXISTS is_pinned BOOLEAN NOT NULL DEFAULT false,
 ADD COLUMN IF NOT EXISTS is_bot_reply BOOLEAN NOT NULL DEFAULT false,
 ADD COLUMN IF NOT EXISTS parent_id UUID
   REFERENCES refinery_community_posts(id),
 ADD COLUMN IF NOT EXISTS skill TEXT
   CHECK(skill IS NULL OR skill IN('graphic-design','data-analysis',
     'video-editing','virtual-assistance','ai-automation')),
 ADD COLUMN IF NOT EXISTS answered_at TIMESTAMPTZ,
 ADD COLUMN IF NOT EXISTS flagged_reason TEXT;
CREATE INDEX IF NOT EXISTS refinery_community_pinned_idx
 ON refinery_community_posts(is_pinned, status, created_at DESC);

-- Per-student moderation state: warn -> mute -> report/ban ladder.
CREATE TABLE IF NOT EXISTS refinery_student_moderation(
 student_id UUID PRIMARY KEY REFERENCES students(id),
 warnings INTEGER NOT NULL DEFAULT 0 CHECK(warnings >= 0),
 muted_until TIMESTAMPTZ,
 banned_at TIMESTAMPTZ,
 ban_reason TEXT,
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now());

-- Every moderator action, for REFINERY admin + weekly digest.
CREATE TABLE IF NOT EXISTS refinery_moderation_events(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID REFERENCES students(id),
 post_id UUID REFERENCES refinery_community_posts(id),
 action TEXT NOT NULL CHECK(action IN(
   'block','warn','mute','report','hide','restore','pin','unpin',
   'ban','unban','auto_answer','escalate','emmanuel_answer')),
 reasons TEXT[] NOT NULL DEFAULT '{}',
 detail TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS refinery_moderation_events_idx
 ON refinery_moderation_events(created_at DESC);

-- Ask Emmanuel queue: questions the moderator could not answer.
CREATE TABLE IF NOT EXISTS refinery_ask_queue(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 post_id UUID NOT NULL UNIQUE
   REFERENCES refinery_community_posts(id),
 student_id UUID REFERENCES students(id),
 status TEXT NOT NULL DEFAULT 'waiting'
   CHECK(status IN('waiting','answered')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 answered_at TIMESTAMPTZ);
CREATE INDEX IF NOT EXISTS refinery_ask_queue_waiting_idx
 ON refinery_ask_queue(status, created_at);

DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='learnwise_app') THEN
 GRANT SELECT,INSERT,UPDATE,DELETE ON refinery_student_moderation,
   refinery_moderation_events, refinery_ask_queue TO learnwise_app;
END IF; END $$;

-- Maximum upscale: triage, duplicates, drafts, showcase, badges.
ALTER TABLE refinery_ask_queue
 ADD COLUMN IF NOT EXISTS priority_score INTEGER NOT NULL DEFAULT 10,
 ADD COLUMN IF NOT EXISTS priority_label TEXT NOT NULL DEFAULT 'normal'
   CHECK(priority_label IN('urgent','high','normal','low')),
 ADD COLUMN IF NOT EXISTS duplicate_of UUID
   REFERENCES refinery_community_posts(id),
 ADD COLUMN IF NOT EXISTS draft_answer TEXT,
 ADD COLUMN IF NOT EXISTS sentiment TEXT NOT NULL DEFAULT 'neutral';
CREATE INDEX IF NOT EXISTS refinery_ask_queue_priority_idx
 ON refinery_ask_queue(status, priority_score DESC, created_at);

CREATE TABLE IF NOT EXISTS refinery_showcase(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID NOT NULL REFERENCES students(id),
 skill TEXT NOT NULL CHECK(skill IN('graphic-design','data-analysis',
   'video-editing','virtual-assistance','ai-automation')),
 title TEXT NOT NULL CHECK(char_length(title) BETWEEN 3 AND 160),
 body TEXT NOT NULL CHECK(char_length(body) BETWEEN 2 AND 1000),
 status TEXT NOT NULL DEFAULT 'submitted'
   CHECK(status IN('submitted','featured','needs_work','hidden')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 featured_at TIMESTAMPTZ);

-- Audit log is refinery_moderation_events (every moderator/admin
-- action). Escalation alerts: only urgent/safeguarding queue rows
-- (priority_label='urgent') alert Emmanuel; the rest wait for the
-- Wednesday session and weekly digest. Free-plan friendly: all
-- checks are in-app rules, no paid AI/API calls.
DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='learnwise_app') THEN
 GRANT SELECT,INSERT,UPDATE,DELETE ON refinery_showcase TO learnwise_app;
END IF; END $$;

-- Video teaching aids: external embeds only (YouTube unlisted / Vimeo).
-- No video files in Render/Neon/repo (free-plan safe). Normal = 1 video
-- per topic, Podcast = up to 3. Admin sets a link per slot; slots are
-- created on demand by the admin endpoint (no 872-row seed needed).
CREATE TABLE IF NOT EXISTS topic_video_slots (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  subject_slug TEXT NOT NULL,
  class_level TEXT NOT NULL CHECK (class_level IN ('SS1','SS2','SS3')),
  topic_title TEXT NOT NULL,
  topic_id UUID REFERENCES topics(id) ON DELETE SET NULL,
  audio_style TEXT NOT NULL CHECK (audio_style IN ('normal','podcast')),
  slot_index INTEGER NOT NULL CHECK (
    (audio_style='normal' AND slot_index=1)
    OR (audio_style='podcast' AND slot_index BETWEEN 1 AND 3)),
  provider TEXT NOT NULL CHECK (provider IN ('youtube','vimeo')),
  video_id TEXT NOT NULL,
  embed_url TEXT NOT NULL,
  poster_url TEXT,
  title TEXT,
  status TEXT NOT NULL DEFAULT 'ready' CHECK (status IN ('pending','ready','hidden')),
  updated_by UUID REFERENCES admin_users(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (subject_slug, class_level, topic_title, audio_style, slot_index)
);
CREATE INDEX IF NOT EXISTS topic_video_slots_topic_idx
  ON topic_video_slots(topic_id, audio_style, slot_index);
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='learnwise_app') THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON topic_video_slots TO learnwise_app;
  END IF;
END $$;

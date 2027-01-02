-- On-demand audio generation queue/cache (see AUDIO_GENERATION.md).
-- An entitled student's request for a not-yet-ready style creates ONE
-- deduped queue row per (topic, style, script hash). The parent/owner
-- batch-generates the MP3 (generate_audio_batch.py + TTS CLI), uploads it
-- via the admin audio-slot endpoint, and review-approval flips the slot
-- to 'ready' = the cache. Later requests are cache hits served through
-- the existing signed private-audio player. No TTS runs in production.
CREATE TABLE IF NOT EXISTS audio_generation_requests (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  topic_id UUID NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
  audio_style TEXT NOT NULL CHECK (audio_style IN ('normal','podcast')),
  script_sha256 CHAR(64),
  status TEXT NOT NULL DEFAULT 'queued'
    CHECK (status IN ('queued','generating','ready','failed')),
  request_count INTEGER NOT NULL DEFAULT 1 CHECK (request_count > 0),
  first_requested_by UUID REFERENCES students(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (topic_id, audio_style)
);
CREATE INDEX IF NOT EXISTS audio_generation_requests_status_idx
  ON audio_generation_requests(status, created_at);
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='learnwise_app') THEN
    GRANT SELECT, INSERT, UPDATE ON audio_generation_requests TO learnwise_app;
  END IF;
END $$;

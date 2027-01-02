-- Video recommendations by duration band (Short <=8m / Medium 9-25m /
-- Long 26m+), like the PSB Telegram project. Normal unlocks Short;
-- Podcast unlocks Short+Medium+Long. External embeds only, no files.
-- Also widen class_level to JSS1-SS3 (034 was SS-only).
ALTER TABLE topic_video_slots ADD COLUMN IF NOT EXISTS band TEXT;
ALTER TABLE topic_video_slots ADD COLUMN IF NOT EXISTS channel_name TEXT;
ALTER TABLE topic_video_slots ADD COLUMN IF NOT EXISTS duration_seconds INTEGER;
UPDATE topic_video_slots SET band = CASE slot_index
  WHEN 1 THEN 'short' WHEN 2 THEN 'medium' ELSE 'long' END
 WHERE band IS NULL;
DO $$ DECLARE r RECORD; BEGIN
 FOR r IN SELECT conname FROM pg_constraint
  WHERE conrelid='topic_video_slots'::regclass AND contype='c'
    AND pg_get_constraintdef(oid) LIKE '%class_level%' LOOP
  EXECUTE format('ALTER TABLE topic_video_slots DROP CONSTRAINT %I', r.conname);
 END LOOP;
 IF NOT EXISTS (SELECT 1 FROM pg_constraint
   WHERE conname='topic_video_slots_class_level_check') THEN
  ALTER TABLE topic_video_slots ADD CONSTRAINT topic_video_slots_class_level_check
   CHECK (class_level IN ('JSS1','JSS2','JSS3','SS1','SS2','SS3'));
 END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_constraint
   WHERE conname='topic_video_slots_band_check') THEN
  ALTER TABLE topic_video_slots ADD CONSTRAINT topic_video_slots_band_check
   CHECK (band IS NULL OR band IN ('short','medium','long'));
 END IF;
END $$;
CREATE INDEX IF NOT EXISTS topic_video_slots_band_idx
  ON topic_video_slots(subject_slug, class_level, topic_title, band);

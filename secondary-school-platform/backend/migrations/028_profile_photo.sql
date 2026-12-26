-- Built-in avatar choice + private profile photo stored in the database.
-- No external/object storage: profile_photo_data is base64 of a PNG/JPEG/WebP
-- image capped at 512 KB by the application (backend/profile_photo.py) and
-- by the length check below (ceil(524288 / 3) * 4 = 699052 base64 chars).
-- The photo is only served to its own signed-in owner; students under
-- guardian consent cannot upload one (enforced in profile_photo.py).

ALTER TABLE students
  ADD COLUMN IF NOT EXISTS avatar_id TEXT
    CHECK (avatar_id IS NULL OR avatar_id IN (
      'avatar-owl','avatar-book','avatar-rocket','avatar-atom',
      'avatar-leaf','avatar-globe','avatar-star','avatar-flask',
      'avatar-pencil','avatar-calculator','avatar-music','avatar-trophy'
    )),
  ADD COLUMN IF NOT EXISTS profile_photo_data TEXT
    CHECK (profile_photo_data IS NULL OR length(profile_photo_data) <= 699052),
  ADD COLUMN IF NOT EXISTS profile_photo_mime TEXT
    CHECK (profile_photo_mime IS NULL OR profile_photo_mime IN (
      'image/png','image/jpeg','image/webp'
    )),
  ADD COLUMN IF NOT EXISTS profile_photo_updated_at TIMESTAMPTZ;

-- Photo columns are all-or-nothing.
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'students_profile_photo_complete_check'
  ) THEN
    ALTER TABLE students
      ADD CONSTRAINT students_profile_photo_complete_check CHECK (
        (profile_photo_data IS NULL AND profile_photo_mime IS NULL
         AND profile_photo_updated_at IS NULL)
        OR
        (profile_photo_data IS NOT NULL AND profile_photo_mime IS NOT NULL
         AND profile_photo_updated_at IS NOT NULL)
      );
  END IF;
END $$;

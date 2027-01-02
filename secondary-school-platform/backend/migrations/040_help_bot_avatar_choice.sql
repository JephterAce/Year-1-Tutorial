-- Student details + chosen help-bot avatar (10 male + 10 female picker).
-- Gender drives the random default face; students may pick any face.
ALTER TABLE students ADD COLUMN IF NOT EXISTS gender TEXT
  CHECK (gender IS NULL OR gender IN ('male','female','prefer_not_say','prefer_not_to_say'));
ALTER TABLE students ADD COLUMN IF NOT EXISTS date_of_birth DATE;
ALTER TABLE students ADD COLUMN IF NOT EXISTS school TEXT;
ALTER TABLE students ADD COLUMN IF NOT EXISTS phone TEXT;
ALTER TABLE students ADD COLUMN IF NOT EXISTS parent_email TEXT;
ALTER TABLE students ADD COLUMN IF NOT EXISTS help_bot_avatar_gender TEXT
  CHECK (help_bot_avatar_gender IS NULL OR help_bot_avatar_gender IN ('male','female'));
ALTER TABLE students ADD COLUMN IF NOT EXISTS help_bot_avatar_index INTEGER
  CHECK (help_bot_avatar_index IS NULL OR help_bot_avatar_index BETWEEN 1 AND 10);

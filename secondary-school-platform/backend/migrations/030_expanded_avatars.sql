-- Expanded built-in avatars: the original 12 icons (migration 028) plus 24
-- original generic archetypes (Ninja Scholar, Fashion Star, Sea Buddy, ...)
-- drawn as inline SVG in frontend/avatars.js. No copyrighted characters.
-- Replaces the avatar_id CHECK from 028 (auto-named students_avatar_id_check
-- by Postgres for the inline column check) with a named constraint covering
-- every id in backend/profile_photo.py AVATAR_IDS. Existing avatar choices
-- and profile photos are untouched.

ALTER TABLE students ADD COLUMN IF NOT EXISTS avatar_id TEXT;

ALTER TABLE students DROP CONSTRAINT IF EXISTS students_avatar_id_check;

ALTER TABLE students
  ADD CONSTRAINT students_avatar_id_check CHECK (
    avatar_id IS NULL OR avatar_id IN (
      'avatar-owl', 'avatar-book', 'avatar-rocket',
      'avatar-atom', 'avatar-leaf', 'avatar-globe',
      'avatar-star', 'avatar-flask', 'avatar-pencil',
      'avatar-calculator', 'avatar-music', 'avatar-trophy',
      'avatar-ninja-scholar', 'avatar-alien-hero', 'avatar-shadow-hunter',
      'avatar-caped-guardian', 'avatar-armoured-knight', 'avatar-football-star',
      'avatar-boy-scientist', 'avatar-king-scholar', 'avatar-fashion-star',
      'avatar-magical-dreamer', 'avatar-girl-scientist', 'avatar-princess-scholar',
      'avatar-mermaid-scholar', 'avatar-afro-queen', 'avatar-coding-queen',
      'avatar-basketball-star', 'avatar-sea-buddy', 'avatar-robot-pal',
      'avatar-super-sprinter', 'avatar-astronaut-explorer', 'avatar-artist-creator',
      'avatar-chef-scholar', 'avatar-gamer-scholar', 'avatar-nature-guardian'
    )
  );

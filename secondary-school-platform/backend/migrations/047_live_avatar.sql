-- ALIVE ME live avatar: static free, live+speaking in Fun Zone.
-- Apply after 046 at 1 Jan restore.
CREATE TABLE IF NOT EXISTS student_live_avatars(
 student_id UUID PRIMARY KEY REFERENCES students(id),
 photo_data TEXT NOT NULL, photo_mime TEXT NOT NULL
  CHECK(photo_mime IN('image/png','image/jpeg','image/webp')),
 style TEXT NOT NULL DEFAULT 'exact_professional'
  CHECK(style IN('exact_professional','exact_professional_green',
                 'playful_student','playful_champion')),
 voice TEXT NOT NULL DEFAULT 'warm_teacher'
  CHECK(voice IN('warm_teacher','playful_friend','calm_coach',
                 'energetic_champion','nigerian_friendly')),
 consent_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 parent_consent_confirmed BOOLEAN NOT NULL DEFAULT false,
 share_public BOOLEAN NOT NULL DEFAULT false,
 parent_code_hash TEXT,
 moderation_status TEXT NOT NULL DEFAULT 'approved'
  CHECK(moderation_status IN('approved','flagged_review')),
 flag_reason TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS live_avatar_audit(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID REFERENCES students(id),
 action TEXT NOT NULL, detail TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS live_avatar_parent_code_idx
 ON student_live_avatars(parent_code_hash) WHERE parent_code_hash IS NOT NULL;
CREATE INDEX IF NOT EXISTS live_avatar_audit_student_idx
 ON live_avatar_audit(student_id,created_at);
DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='learnwise_app') THEN
 GRANT SELECT,INSERT,UPDATE,DELETE ON student_live_avatars,live_avatar_audit TO learnwise_app;
END IF; END $$;

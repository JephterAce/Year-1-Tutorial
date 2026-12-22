-- Notification Centre: admin broadcasts delivered to students who have not
-- turned notifications off. Delivery is a per-student row (read/unread is
-- per student); a student whose preference is off at broadcast time gets
-- no row, so turning notifications back on does not replay old broadcasts.
CREATE TABLE IF NOT EXISTS student_notification_preferences (
  student_id UUID PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
  notifications_enabled BOOLEAN NOT NULL DEFAULT true,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS notification_broadcasts (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  title TEXT NOT NULL CHECK (char_length(title) BETWEEN 3 AND 120),
  body TEXT NOT NULL CHECK (char_length(body) BETWEEN 3 AND 1000),
  link_url TEXT CHECK (
    link_url IS NULL
    OR (link_url LIKE '/%' AND link_url NOT LIKE '//%')
  ),
  created_by_admin_id UUID REFERENCES admin_users(id) ON DELETE SET NULL,
  delivered_count INTEGER NOT NULL DEFAULT 0 CHECK (delivered_count >= 0),
  skipped_opted_out_count INTEGER NOT NULL DEFAULT 0
    CHECK (skipped_opted_out_count >= 0),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS student_notifications (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  broadcast_id UUID REFERENCES notification_broadcasts(id) ON DELETE CASCADE,
  kind TEXT NOT NULL DEFAULT 'broadcast' CHECK (kind IN ('broadcast', 'system')),
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  link_url TEXT,
  read_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (student_id, broadcast_id)
);

CREATE INDEX IF NOT EXISTS student_notifications_recent_idx
  ON student_notifications(student_id, created_at DESC);
CREATE INDEX IF NOT EXISTS student_notifications_unread_idx
  ON student_notifications(student_id) WHERE read_at IS NULL;
CREATE INDEX IF NOT EXISTS notification_broadcasts_recent_idx
  ON notification_broadcasts(created_at DESC);

DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'learnwise_app') THEN
    GRANT SELECT, INSERT, UPDATE ON student_notification_preferences TO learnwise_app;
    GRANT SELECT, INSERT, UPDATE ON notification_broadcasts TO learnwise_app;
    GRANT SELECT, INSERT, UPDATE ON student_notifications TO learnwise_app;
  END IF;
END $$;

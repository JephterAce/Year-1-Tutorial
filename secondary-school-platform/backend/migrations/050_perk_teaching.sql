-- Homepage perk board teaching: tour completion, perk taps,
-- never-repeated daily reminders queued for notification + email.
-- Apply after 049 at 1 Jan restore.
CREATE TABLE IF NOT EXISTS perk_tour_progress(
 actor_type TEXT NOT NULL CHECK(actor_type IN('student','parent')),
 actor_key TEXT NOT NULL,
 completed_at TIMESTAMPTZ,
 replay_count INT NOT NULL DEFAULT 0,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(actor_type,actor_key));
CREATE TABLE IF NOT EXISTS perk_taps(
 actor_type TEXT NOT NULL CHECK(actor_type IN('student','parent')),
 actor_key TEXT NOT NULL,
 perk_id TEXT NOT NULL,
 taps INT NOT NULL DEFAULT 0,
 last_tap_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(actor_type,actor_key,perk_id));
CREATE INDEX IF NOT EXISTS perk_taps_perk_idx ON perk_taps(perk_id);
CREATE TABLE IF NOT EXISTS perk_reminder_history(
 actor_type TEXT NOT NULL CHECK(actor_type IN('student','parent')),
 actor_key TEXT NOT NULL,
 script_id TEXT NOT NULL,
 sent_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(actor_type,actor_key,script_id));
CREATE TABLE IF NOT EXISTS perk_reminder_queue(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 actor_type TEXT NOT NULL CHECK(actor_type IN('student','parent')),
 actor_key TEXT NOT NULL,
 to_email TEXT,
 perk_id TEXT NOT NULL,
 script_id TEXT NOT NULL,
 channel TEXT NOT NULL CHECK(channel IN('notification','email')),
 title TEXT NOT NULL, body TEXT NOT NULL,
 scheduled_for DATE NOT NULL DEFAULT CURRENT_DATE,
 status TEXT NOT NULL DEFAULT 'queued'
  CHECK(status IN('queued','sent','failed')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), sent_at TIMESTAMPTZ,
 UNIQUE(actor_type,actor_key,channel,scheduled_for));
CREATE INDEX IF NOT EXISTS perk_reminder_queue_status_idx
 ON perk_reminder_queue(status,scheduled_for);

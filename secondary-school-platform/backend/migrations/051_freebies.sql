-- Freebie engine (Emmanuel, 2026-12-31): combo freebies are granted
-- automatically after verified payment, shown in a My Freebies wallet,
-- announced more than once, reminded frequently while unused, and
-- NEVER expire (there is deliberately no expires_at column anywhere).
-- Generic engine only: no combo pack or price is created here. Grant
-- rules ship inactive; Emmanuel approves exact packs/prices first,
-- then a rule is switched on in REFINERY. Apply after 050.
CREATE TABLE IF NOT EXISTS freebie_definitions(
 key TEXT PRIMARY KEY,
 title TEXT NOT NULL,
 plain TEXT NOT NULL,
 category TEXT NOT NULL DEFAULT 'learn'
  CHECK(category IN('learn','fun','proof','other')),
 how_to_use TEXT NOT NULL DEFAULT '',
 active BOOLEAN NOT NULL DEFAULT true,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS freebie_grant_rules(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 trigger_key TEXT NOT NULL,
 freebie_key TEXT NOT NULL REFERENCES freebie_definitions(key),
 quantity INT NOT NULL DEFAULT 1 CHECK(quantity BETWEEN 1 AND 20),
 active BOOLEAN NOT NULL DEFAULT false,
 note TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 UNIQUE(trigger_key,freebie_key));
CREATE INDEX IF NOT EXISTS freebie_rules_trigger_idx
 ON freebie_grant_rules(trigger_key) WHERE active;
CREATE TABLE IF NOT EXISTS student_freebies(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 freebie_key TEXT NOT NULL REFERENCES freebie_definitions(key),
 batch_id UUID NOT NULL DEFAULT gen_random_uuid(),
 unit_index INT NOT NULL DEFAULT 0,
 source TEXT NOT NULL DEFAULT 'verified_payment'
  CHECK(source IN('verified_payment','admin','promo')),
 source_ref TEXT NOT NULL,
 trigger_key TEXT,
 status TEXT NOT NULL DEFAULT 'unused'
  CHECK(status IN('unused','used')),
 granted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 used_at TIMESTAMPTZ,
 last_reminded_at TIMESTAMPTZ,
 reminder_count INT NOT NULL DEFAULT 0,
 UNIQUE(student_id,source,source_ref,freebie_key,unit_index));
CREATE INDEX IF NOT EXISTS student_freebies_wallet_idx
 ON student_freebies(student_id,status,granted_at DESC);
CREATE INDEX IF NOT EXISTS student_freebies_reminder_idx
 ON student_freebies(status,last_reminded_at) WHERE status='unused';
CREATE TABLE IF NOT EXISTS freebie_announcements(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 batch_id UUID,
 freebie_key TEXT NOT NULL,
 channel TEXT NOT NULL
  CHECK(channel IN('immediate','perk_board','notification','email')),
 kind TEXT NOT NULL DEFAULT 'announcement'
  CHECK(kind IN('announcement','reminder')),
 title TEXT NOT NULL, body TEXT NOT NULL,
 scheduled_for DATE NOT NULL DEFAULT CURRENT_DATE,
 status TEXT NOT NULL DEFAULT 'queued'
  CHECK(status IN('queued','shown','sent','cancelled')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 shown_at TIMESTAMPTZ,
 UNIQUE(student_id,batch_id,freebie_key,channel,kind,scheduled_for));
CREATE INDEX IF NOT EXISTS freebie_announcements_queue_idx
 ON freebie_announcements(status,channel,scheduled_for);
CREATE TABLE IF NOT EXISTS freebie_audit(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID,
 action TEXT NOT NULL, detail TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now());
-- Starter catalogue only (definitions, no prices, no active rules).
INSERT INTO freebie_definitions(key,title,plain,category,how_to_use) VALUES
 ('extra_topic','Extra topic','One extra topic opened for you free.','learn',
  'Open My Freebies, tap Use, then pick the topic you want.'),
 ('streak_freeze','Streak freeze','One day your streak is protected if you miss a day.','fun',
  'Open My Freebies and tap Use on the day you need it.'),
 ('mock_session','Mock session','One full mock practice session, free.','proof',
  'Open My Freebies, tap Use, then start your mock in TEST DRILLER.'),
 ('weak_area_report','Weak-area report','A clear report of your weak areas and what to fix first.','proof',
  'Open My Freebies and tap Use to see your report.'),
 ('refinery_first_lesson','Refinery first lesson','The first lesson of a Refinery tech skill, free.','learn',
  'Open My Freebies, tap Use, then pick your skill in Refinery.'),
 ('study_plan','Personal study plan','A simple study plan made for your class and exam date.','learn',
  'Open My Freebies and tap Use to see your plan.'),
 ('twin_accessory','My AI Twin accessory','A fun accessory for your My AI Twin.','fun',
  'Open My Freebies, tap Use, then dress your twin in My AI Twin.'),
 ('exam_drill','Exam drill','One focused exam drill session, free.','proof',
  'Open My Freebies, tap Use, then drill in TEST DRILLER.')
ON CONFLICT(key) DO NOTHING;

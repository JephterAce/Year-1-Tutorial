-- Combo offers (Emmanuel approved exact packs/prices 2026-12-31).
-- Apply after 051. Freebies never expire: no expiry column here or in
-- student_freebies. Grant rules active for the 5 approved packs only.
CREATE TABLE IF NOT EXISTS combo_purchases(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 payment_id UUID NOT NULL UNIQUE,
 pack_key TEXT NOT NULL,
 class_level TEXT NOT NULL,
 subjects JSONB NOT NULL DEFAULT '[]'::jsonb,
 topic_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
 pick_mode TEXT NOT NULL DEFAULT 'hand'
  CHECK(pick_mode IN('hand','smart','surprise')),
 swaps_left INT NOT NULL DEFAULT 2 CHECK(swaps_left BETWEEN 0 AND 2),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS combo_purchases_student_idx
 ON combo_purchases(student_id,created_at DESC);
CREATE TABLE IF NOT EXISTS combo_parent_grants(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID NOT NULL REFERENCES students(id) ON DELETE CASCADE,
 payment_id UUID NOT NULL UNIQUE,
 plan TEXT NOT NULL DEFAULT 'basic',
 weekly_report BOOLEAN NOT NULL DEFAULT true,
 activated BOOLEAN NOT NULL DEFAULT false,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now());
INSERT INTO freebie_definitions(key,title,plain,category,how_to_use) VALUES
 ('daily_quiz_pass','Daily quiz pass','Extra daily quiz entry, free.','fun','Open My Freebies and tap Use.'),
 ('twin_sticker','My AI Twin sticker','A sticker for your twin.','fun','Open My Freebies, tap Use, dress your twin.'),
 ('flashcard_pack','Flashcard pack','Quick question cards to revise fast.','learn','Open My Freebies and tap Use.'),
 ('parent_progress_note','Parent progress note','A clear progress note for your parent.','proof','Open My Freebies and tap Use.'),
 ('exam_timetable','Exam timetable','Your exam countdown timetable.','proof','Open My Freebies and tap Use.'),
 ('score_card','Score card','Your practice score card.','proof','Open My Freebies and tap Use.'),
 ('priority_ask_emmanuel','Priority Ask Emmanuel question','Your question jumps the queue.','learn','Open My Freebies and tap Use before Ask Emmanuel.'),
 ('holiday_study_plan','Holiday study plan','Small-small daily holiday plan.','learn','Open My Freebies and tap Use.'),
 ('battle_pass','Battle pass','Extra quick question battle entry.','fun','Open My Freebies and tap Use.'),
 ('twin_outfit','My AI Twin outfit','An outfit for your twin.','fun','Open My Freebies, tap Use, dress your twin.'),
 ('completion_badge','Completion badge','Badge when you finish.','proof','Open My Freebies and tap Use.'),
 ('sibling_fun_taste','Sibling Fun Zone taste','Your sibling tastes Fun Zone free.','fun','Open My Freebies and tap Use.'),
 ('twin_background','My AI Twin background','A background for your twin.','fun','Open My Freebies, tap Use, dress your twin.'),
 ('side_hustle_share_kit','Side Hustle share kit','Ready words to share and earn 10%.','other','Open My Freebies and tap Use.'),
 ('family_progress_card','Family progress card','Family progress in one card.','proof','Open My Freebies and tap Use.')
ON CONFLICT(key) DO NOTHING;
INSERT INTO freebie_grant_rules(trigger_key,freebie_key,quantity,active,note) VALUES
 ('weekend_catch_up','extra_topic',1,true,'approved 2026-12-31'),
 ('weekend_catch_up','daily_quiz_pass',1,true,'approved 2026-12-31'),
 ('weekend_catch_up','streak_freeze',1,true,'approved 2026-12-31'),
 ('weekend_catch_up','twin_sticker',1,true,'approved 2026-12-31'),
 ('two_subjects_one_plan','weak_area_report',1,true,'approved 2026-12-31'),
 ('two_subjects_one_plan','mock_session',2,true,'approved 2026-12-31'),
 ('two_subjects_one_plan','flashcard_pack',1,true,'approved 2026-12-31'),
 ('two_subjects_one_plan','parent_progress_note',1,true,'approved 2026-12-31'),
 ('waec_jamb_ready','exam_timetable',1,true,'approved 2026-12-31'),
 ('waec_jamb_ready','mock_session',4,true,'approved 2026-12-31'),
 ('waec_jamb_ready','score_card',1,true,'approved 2026-12-31'),
 ('waec_jamb_ready','streak_freeze',3,true,'approved 2026-12-31'),
 ('waec_jamb_ready','priority_ask_emmanuel',1,true,'approved 2026-12-31'),
 ('holiday_brain_gym','holiday_study_plan',1,true,'approved 2026-12-31'),
 ('holiday_brain_gym','battle_pass',1,true,'approved 2026-12-31'),
 ('holiday_brain_gym','twin_outfit',1,true,'approved 2026-12-31'),
 ('holiday_brain_gym','completion_badge',1,true,'approved 2026-12-31'),
 ('parent_child_duo','sibling_fun_taste',1,true,'approved 2026-12-31'),
 ('parent_child_duo','twin_background',1,true,'approved 2026-12-31'),
 ('parent_child_duo','side_hustle_share_kit',1,true,'approved 2026-12-31'),
 ('parent_child_duo','family_progress_card',1,true,'approved 2026-12-31')
ON CONFLICT(trigger_key,freebie_key) DO UPDATE
 SET quantity=EXCLUDED.quantity, active=true;

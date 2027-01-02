-- Parent section: invite, Parent Pay, free deeper weekly report,
-- encouragement, gift month, Refinery for parents, Write Admin.
-- Apply after 047 at 1 Jan restore.
CREATE TABLE IF NOT EXISTS parent_links(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID NOT NULL REFERENCES students(id),
 parent_name TEXT, parent_email TEXT NOT NULL, code_hash TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'invited'
  CHECK(status IN('invited','active','revoked')),
 weekly_report_enabled BOOLEAN NOT NULL DEFAULT true,
 invited_at TIMESTAMPTZ NOT NULL DEFAULT now(), linked_at TIMESTAMPTZ,
 last_view_at TIMESTAMPTZ,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 UNIQUE(student_id,parent_email));
CREATE INDEX IF NOT EXISTS parent_links_code_idx ON parent_links(code_hash);
CREATE TABLE IF NOT EXISTS parent_email_queue(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 link_id UUID REFERENCES parent_links(id), to_email TEXT NOT NULL,
 subject TEXT NOT NULL, body TEXT NOT NULL, kind TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'queued'
  CHECK(status IN('queued','sent','failed')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), sent_at TIMESTAMPTZ);
CREATE TABLE IF NOT EXISTS parent_encouragements(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 link_id UUID REFERENCES parent_links(id),
 student_id UUID NOT NULL REFERENCES students(id), message TEXT NOT NULL,
 seen_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS parent_weekly_reports(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 link_id UUID NOT NULL REFERENCES parent_links(id),
 student_id UUID NOT NULL REFERENCES students(id),
 week_start DATE NOT NULL, report JSONB NOT NULL,
 email_status TEXT NOT NULL DEFAULT 'queued',
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 UNIQUE(link_id,week_start));
CREATE TABLE IF NOT EXISTS parent_admin_messages(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 link_id UUID REFERENCES parent_links(id),
 student_id UUID NOT NULL REFERENCES students(id),
 parent_email TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'new'
  CHECK(status IN('new','read','replied')),
 reply_body TEXT, replied_at TIMESTAMPTZ,
 email_relay_status TEXT NOT NULL DEFAULT 'queued',
 created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS parent_payments(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 payment_id UUID, provider_reference TEXT NOT NULL UNIQUE,
 link_id UUID REFERENCES parent_links(id),
 student_id UUID NOT NULL REFERENCES students(id),
 payer_email TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN('fun_zone','all_access','gift_month',
                                   'parent_refinery')),
 service_code TEXT, plan TEXT, skill TEXT,
 weeks INT NOT NULL DEFAULT 1, amount_kobo INT NOT NULL CHECK(amount_kobo>0),
 status TEXT NOT NULL DEFAULT 'initialized'
  CHECK(status IN('initialized','successful','failed')),
 receipt_parent_status TEXT, receipt_child_status TEXT,
 fulfilled_at TIMESTAMPTZ,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS parent_refinery_interest(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 link_id UUID NOT NULL REFERENCES parent_links(id),
 parent_email TEXT NOT NULL, skill TEXT NOT NULL, plan TEXT NOT NULL,
 note TEXT, status TEXT NOT NULL DEFAULT 'interested',
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 UNIQUE(link_id,skill,plan));
CREATE TABLE IF NOT EXISTS parent_refinery_entitlements(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 link_id UUID REFERENCES parent_links(id), parent_email TEXT NOT NULL,
 skill TEXT, plan TEXT NOT NULL, source_ref TEXT NOT NULL UNIQUE,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS parent_audit(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID REFERENCES students(id), action TEXT NOT NULL,
 detail TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now());
DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='learnwise_app') THEN
 GRANT SELECT,INSERT,UPDATE,DELETE ON parent_links,parent_email_queue,
  parent_encouragements,parent_weekly_reports,parent_admin_messages,
  parent_payments,parent_refinery_interest,parent_refinery_entitlements,
  parent_audit TO learnwise_app;
END IF; END $$;
-- Parent free live AI Twin + parent-child chat + notifications.
CREATE TABLE IF NOT EXISTS parent_twins(
 link_id UUID PRIMARY KEY REFERENCES parent_links(id),
 photo_data TEXT NOT NULL, photo_mime TEXT NOT NULL
  CHECK(photo_mime IN('image/png','image/jpeg','image/webp')),
 style TEXT NOT NULL DEFAULT 'exact_professional',
 voice TEXT NOT NULL DEFAULT 'warm_teacher',
 consent_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 moderation_status TEXT NOT NULL DEFAULT 'approved'
  CHECK(moderation_status IN('approved','flagged_review')),
 flag_reason TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS parent_child_messages(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 link_id UUID NOT NULL REFERENCES parent_links(id),
 student_id UUID NOT NULL REFERENCES students(id),
 sender TEXT NOT NULL CHECK(sender IN('parent','child')),
 body TEXT NOT NULL, seen_at TIMESTAMPTZ,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS parent_notifications(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 audience TEXT NOT NULL CHECK(audience IN('parent','child')),
 link_id UUID REFERENCES parent_links(id),
 student_id UUID NOT NULL REFERENCES students(id),
 kind TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
 deep_link TEXT NOT NULL, seen_at TIMESTAMPTZ,
 email_status TEXT NOT NULL DEFAULT 'queued',
 created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS parent_child_msg_idx
 ON parent_child_messages(student_id,created_at);
CREATE INDEX IF NOT EXISTS parent_notif_idx
 ON parent_notifications(audience,student_id,seen_at);
DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='learnwise_app') THEN
 GRANT SELECT,INSERT,UPDATE,DELETE ON parent_twins,
  parent_child_messages,parent_notifications TO learnwise_app;
END IF; END $$;

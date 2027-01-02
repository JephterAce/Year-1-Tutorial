-- Think Tank Side Hustle referrals (like PSB): 10% of first verified payment.
-- Apply after 045 at 1 Jan restore.
CREATE TABLE IF NOT EXISTS referral_codes(
 student_id UUID PRIMARY KEY REFERENCES students(id),
 code TEXT NOT NULL UNIQUE CHECK(code ~ '^[A-Z0-9]{6,12}$'),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS referral_attributions(
 referred_student_id UUID PRIMARY KEY REFERENCES students(id),
 referrer_student_id UUID NOT NULL REFERENCES students(id),
 code TEXT NOT NULL, fraud_flags TEXT[] NOT NULL DEFAULT '{}',
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 CHECK(referred_student_id <> referrer_student_id));
CREATE TABLE IF NOT EXISTS referral_wallets(
 student_id UUID PRIMARY KEY REFERENCES students(id),
 frozen_at TIMESTAMPTZ, freeze_reason TEXT,
 bank_name TEXT, account_number TEXT, account_name TEXT,
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS referral_earnings(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 referrer_student_id UUID NOT NULL REFERENCES students(id),
 referred_student_id UUID NOT NULL UNIQUE REFERENCES students(id),
 payment_id UUID NOT NULL UNIQUE, payment_amount_kobo BIGINT NOT NULL CHECK(payment_amount_kobo>0),
 amount_kobo BIGINT NOT NULL CHECK(amount_kobo>0),
 status TEXT NOT NULL DEFAULT 'held' CHECK(status IN('held','available','requested','paid','reversed')),
 fraud_flags TEXT[] NOT NULL DEFAULT '{}',
 available_at TIMESTAMPTZ NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS referral_payouts(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id UUID NOT NULL REFERENCES students(id),
 amount_kobo BIGINT NOT NULL CHECK(amount_kobo>=200000 AND amount_kobo<=5000000),
 status TEXT NOT NULL DEFAULT 'requested' CHECK(status IN('requested','approved','paid','rejected')),
 bank_name TEXT, account_number TEXT, account_name TEXT, admin_note TEXT,
 requested_at TIMESTAMPTZ NOT NULL DEFAULT now(), decided_at TIMESTAMPTZ, paid_at TIMESTAMPTZ);
CREATE TABLE IF NOT EXISTS referral_audit(
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(), student_id UUID REFERENCES students(id),
 action TEXT NOT NULL, detail TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS referral_earnings_referrer_idx ON referral_earnings(referrer_student_id,status,available_at);
CREATE INDEX IF NOT EXISTS referral_payouts_status_idx ON referral_payouts(status,requested_at);
DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='learnwise_app') THEN
 GRANT SELECT,INSERT,UPDATE,DELETE ON referral_codes,referral_attributions,referral_wallets,referral_earnings,referral_payouts,referral_audit TO learnwise_app;
END IF; END $$;

-- Guardian approval code: 8-char alternative when the emailed link will not
-- open (e.g. mail-client link rewriting). Only a SHA-256 digest bound to the
-- guardian email is stored, on the same one-time token row as the link, so
-- link and code share expiry and either one consumes both. Idempotent.
ALTER TABLE identity_tokens
  ADD COLUMN IF NOT EXISTS code_hash CHAR(64);

CREATE INDEX IF NOT EXISTS identity_tokens_guardian_code_idx
  ON identity_tokens(code_hash)
  WHERE purpose = 'guardian_consent' AND code_hash IS NOT NULL;

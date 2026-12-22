-- AI-drafted, unofficial, not NERDC-authorised draft curriculum.
-- Draft-only: such sources can never be approved, topics built on them can
-- never be published, and they can never be sold. Teacher verification plus a
-- real reviewed source are required before any publication. Idempotent.
ALTER TABLE curriculum_source_records
  DROP CONSTRAINT IF EXISTS curriculum_source_records_source_kind_check;
ALTER TABLE curriculum_source_records
  ADD CONSTRAINT curriculum_source_records_source_kind_check
  CHECK (source_kind IN ('official_nerdc','school_scheme','teacher_reference',
                         'synthetic_qa','ai_drafted_unofficial','other'));

INSERT INTO curriculum_versions
  (version_code,title,issuing_body,official_source_url,effective_academic_year,
   is_target_version,status,notes)
VALUES
  ('ai_drafted_unofficial_draft',
   'AI-drafted, unofficial, not NERDC-authorised (draft only)',
   'Think Tank (AI-drafted)',
   'https://think-tank.invalid/ai-drafted-unofficial',
   NULL,false,'research',
   'AI-drafted, unofficial, not NERDC-authorised. Draft/review only; never publish or sell from this version.')
ON CONFLICT (version_code) DO UPDATE SET
  title=EXCLUDED.title, issuing_body=EXCLUDED.issuing_body,
  is_target_version=false, status='research', notes=EXCLUDED.notes,
  updated_at=now();

CREATE OR REPLACE FUNCTION learnwise_block_ai_drafted_approval()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE version_code TEXT;
BEGIN
  IF NEW.source_kind = 'ai_drafted_unofficial' THEN
    IF NEW.verification_status = 'approved' THEN
      RAISE EXCEPTION 'AI-drafted, unofficial, not NERDC-authorised sources cannot be approved';
    END IF;
    SELECT v.version_code INTO version_code FROM curriculum_versions v
     WHERE v.id = NEW.curriculum_version_id;
    IF version_code IS DISTINCT FROM 'ai_drafted_unofficial_draft' THEN
      RAISE EXCEPTION 'AI-drafted unofficial sources must use the draft curriculum version';
    END IF;
  END IF;
  RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS curriculum_source_ai_drafted_guard ON curriculum_source_records;
CREATE TRIGGER curriculum_source_ai_drafted_guard
  BEFORE INSERT OR UPDATE ON curriculum_source_records
  FOR EACH ROW EXECUTE FUNCTION learnwise_block_ai_drafted_approval();

CREATE OR REPLACE FUNCTION learnwise_block_ai_drafted_publication()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
  IF (NEW.status = 'published' OR NEW.curriculum_status = 'published') AND (
       EXISTS (SELECT 1 FROM curriculum_source_records c
                WHERE c.id = NEW.curriculum_source_record_id
                  AND c.source_kind = 'ai_drafted_unofficial')
       OR EXISTS (SELECT 1 FROM curriculum_versions v
                   WHERE v.id = NEW.curriculum_version_id
                     AND v.version_code = 'ai_drafted_unofficial_draft')) THEN
    RAISE EXCEPTION 'AI-drafted, unofficial, not NERDC-authorised topics cannot be published';
  END IF;
  RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS topics_ai_drafted_publication_guard ON topics;
CREATE TRIGGER topics_ai_drafted_publication_guard
  BEFORE INSERT OR UPDATE ON topics
  FOR EACH ROW EXECUTE FUNCTION learnwise_block_ai_drafted_publication();

CREATE OR REPLACE FUNCTION learnwise_block_ai_drafted_sale()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM topics t
              LEFT JOIN curriculum_source_records c
                ON c.id = t.curriculum_source_record_id
              LEFT JOIN curriculum_versions v ON v.id = t.curriculum_version_id
             WHERE t.id = NEW.topic_id
               AND (c.source_kind = 'ai_drafted_unofficial'
                    OR v.version_code = 'ai_drafted_unofficial_draft')) THEN
    RAISE EXCEPTION 'AI-drafted, unofficial, not NERDC-authorised topics cannot be sold';
  END IF;
  RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS payment_transactions_ai_drafted_guard ON payment_transactions;
CREATE TRIGGER payment_transactions_ai_drafted_guard
  BEFORE INSERT ON payment_transactions
  FOR EACH ROW EXECUTE FUNCTION learnwise_block_ai_drafted_sale();

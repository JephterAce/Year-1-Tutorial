-- Allow honest synthetic_qa curriculum sources (staging QA only, never official).
ALTER TABLE curriculum_source_records
  DROP CONSTRAINT IF EXISTS curriculum_source_records_source_kind_check;
ALTER TABLE curriculum_source_records
  ADD CONSTRAINT curriculum_source_records_source_kind_check
  CHECK (source_kind IN ('official_nerdc','school_scheme','teacher_reference','synthetic_qa','other'));

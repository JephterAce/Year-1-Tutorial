-- Fix JSS topic loading: migration 035 widened only some tables when
-- applied in condensed form on staging; curriculum_source_records,
-- curriculum_cohort_assignments and assessments kept SS-only checks, so
-- inserting a JSS source record failed and rolled back the whole load
-- (972 new topics missing). Widen EVERY class_level check generically.
DO $$ DECLARE r RECORD; BEGIN
 FOR r IN SELECT conname, conrelid::regclass AS tbl, conrelid AS relid
  FROM pg_constraint
  WHERE contype='c'
    AND pg_get_constraintdef(oid) LIKE '%SS1%SS2%SS3%'
    AND pg_get_constraintdef(oid) NOT LIKE '%JSS1%' LOOP
  EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', r.tbl, r.conname);
  IF EXISTS (SELECT 1 FROM information_schema.columns
             WHERE table_schema='public'
               AND table_name=r.tbl::text
               AND column_name='class_level') THEN
   EXECUTE format(
     'ALTER TABLE %s ADD CONSTRAINT %I CHECK (class_level IS NULL OR '
     'class_level IN (''JSS1'',''JSS2'',''JSS3'',''SS1'',''SS2'',''SS3''))',
     r.tbl, r.conname || '_jss');
  END IF;
 END LOOP; END $$;
-- Subject slug allow-list (migration 029) blocks new JSS/expanded subjects.
ALTER TABLE student_subjects
  DROP CONSTRAINT IF EXISTS student_subjects_subject_slug_check;
DO $$ DECLARE r RECORD; BEGIN
 FOR r IN SELECT conname, conrelid::regclass AS tbl FROM pg_constraint
  WHERE contype='c'
    AND pg_get_constraintdef(oid) LIKE '%subject_slug%'
    AND pg_get_constraintdef(oid) LIKE '%english-language%' LOOP
  EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', r.tbl, r.conname);
 END LOOP; END $$;

-- Separate exam sections: NECO/NABTEB/GCE/Post-UTME/IJMB/JUPEB national
-- (NGN2,000/week) + IGCSE/SAT/IELTS/TOEFL international (NGN5,000/week).
DO $$ DECLARE r RECORD; BEGIN
 FOR r IN SELECT conname, conrelid::regclass AS tbl FROM pg_constraint
  WHERE contype='c' AND pg_get_constraintdef(oid) LIKE '%service_code%'
    AND pg_get_constraintdef(oid) LIKE '%jamb_test%' LOOP
  EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', r.tbl, r.conname);
 END LOOP; END $$;
ALTER TABLE bundle_entitlements ADD CONSTRAINT bundle_entitlements_service_code_check
 CHECK (service_code IN ('study_partners','exam_plan','jamb_test','waec_test','bece_test',
 'neco_test','nabteb_test','gce_test','postutme_test','ijmb_test','jupeb_test',
 'igcse_test','sat_test','ielts_test','toefl_test','all_access'));
DO $$ DECLARE r RECORD; BEGIN
 FOR r IN SELECT conname, conrelid::regclass AS tbl FROM pg_constraint
  WHERE contype='c' AND pg_get_constraintdef(oid) LIKE '%exam%'
    AND pg_get_constraintdef(oid) LIKE '%JAMB%' LOOP
  EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', r.tbl, r.conname);
 END LOOP; END $$;
ALTER TABLE test_centre_attempts ADD CONSTRAINT test_centre_attempts_exam_check
 CHECK (exam IS NULL OR exam IN ('JAMB','WAEC','BECE','NECO','NABTEB','GCE',
 'POSTUTME','IJMB','JUPEB','IGCSE','SAT','IELTS','TOEFL'));

-- How well do you understand tech? Beginner/Intermediate/Expert.
-- Never 'pro'. Apply after 048 at 1 Jan restore.
ALTER TABLE students ADD COLUMN IF NOT EXISTS tech_level TEXT
 NOT NULL DEFAULT 'beginner'
 CHECK(tech_level IN('beginner','intermediate','expert'));
ALTER TABLE parent_links ADD COLUMN IF NOT EXISTS tech_level TEXT
 NOT NULL DEFAULT 'beginner'
 CHECK(tech_level IN('beginner','intermediate','expert'));
CREATE INDEX IF NOT EXISTS students_tech_level_idx ON students(tech_level);
CREATE INDEX IF NOT EXISTS parent_links_tech_level_idx
 ON parent_links(tech_level);

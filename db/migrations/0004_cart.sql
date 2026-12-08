-- The shopping cart: courses a student is considering, saved with their calendar. Stored as course
-- names ([{"subject": "CS", "code": "106B"}]); details are always looked up from the catalog.

ALTER TABLE saved_plans ADD COLUMN cart jsonb NOT NULL DEFAULT '[]';

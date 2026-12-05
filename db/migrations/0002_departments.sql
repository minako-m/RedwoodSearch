-- Department codes with their full names ("PSYCH" -> "Psychology"), so the AI search can map what
-- students say to the codes the catalog uses.

CREATE TABLE departments (
    code   text PRIMARY KEY,    -- "PSYCH", "MS&E"
    name   text NOT NULL,       -- "Psychology"
    school text NOT NULL        -- "School of Humanities and Sciences"
);

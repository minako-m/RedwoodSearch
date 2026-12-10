-- Student profiles, and the undergraduate majors they pick from with each department's contacts.
-- Majors and contacts come from the Stanford Bulletin (ingest/bulletin_contacts.py).

-- One row per department that offers an undergraduate major, from its Bulletin "Contact Us" page.
CREATE TABLE major_departments (
    slug        text PRIMARY KEY,               -- the Bulletin's name in URLs, "computer-science"
    name        text NOT NULL,                  -- "Computer Science"
    website     text,
    address     text,                           -- lines separated by newlines
    phone       text,
    emails      jsonb NOT NULL DEFAULT '[]',    -- [{"label": "Inquiries", "email": "..."}]
    directories jsonb NOT NULL DEFAULT '[]',    -- [{"label": "Administrative Staff", "url": "..."}]
    source_url  text NOT NULL                   -- the Contact Us page
);

CREATE TABLE majors (
    slug       text PRIMARY KEY,                -- "computer-science--bachelor-of-science"
    department text NOT NULL REFERENCES major_departments (slug),
    degree     text NOT NULL CHECK (degree IN ('BA', 'BS')),
    url        text NOT NULL                    -- the major's requirements page
);

-- What the student typed in the Profile tab. Every field is optional.
CREATE TABLE profiles (
    user_id        int PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    major          text REFERENCES majors (slug) ON DELETE SET NULL,
    track          text NOT NULL DEFAULT '',    -- track or concentration within the major
    honors         boolean,                     -- NULL: not said
    graduation     text,                        -- "Spring 2028"
    -- Named department contacts found on request by Claude searching stanford.edu; each one's email
    -- and name were checked to appear on the page it cites. Cleared when the major changes.
    found_contacts jsonb,
    updated_at     timestamptz NOT NULL DEFAULT now()
);

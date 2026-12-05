-- Student accounts (Google sign-in, stanford.edu only), sign-in sessions, and saved calendars.

CREATE TABLE users (
    id serial PRIMARY KEY,
    google_sub text NOT NULL UNIQUE,  -- Google's permanent id for the account
    email text NOT NULL,
    name text NOT NULL DEFAULT '',
    picture_url text,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now()
);

-- Only a SHA-256 hash of each session key is stored, so the table alone can't be used to sign in.
CREATE TABLE sessions (
    token_hash bytea PRIMARY KEY,
    user_id int NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL
);
CREATE INDEX sessions_user_id ON sessions (user_id);

-- One calendar per student: the sections they picked (by term + class id; details are always
-- looked up from the catalog) and their labeled busy times.
CREATE TABLE saved_plans (
    user_id int PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    quarter text NOT NULL DEFAULT 'Autumn',
    sections jsonb NOT NULL DEFAULT '[]',
    busy_times jsonb NOT NULL DEFAULT '[]',
    updated_at timestamptz NOT NULL DEFAULT now()
);

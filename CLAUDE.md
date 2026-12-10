# RedwoodSearch

AI assistant for Stanford ExploreCourses: students describe the quarter they want in plain English and get a
conflict-free schedule built from real catalog data.

## Architecture

- `web/` — React + TypeScript (Vite, Tailwind). Dev server proxies `/api` to the FastAPI server on :8000.
- `api/` — FastAPI routes, Pydantic models, DB queries, Claude tool definitions.
- `core/` — pure Python scheduling logic (conflict checker, schedule search). No I/O, no LLM calls.
- `ingest/` — ExploreCourses XML downloader, parser, prerequisite extractor, and database loader.
- `db/` — database settings, migration runner, and numbered SQL migrations (shared by `api/` and `ingest/`).
- `evals/` — hand-labeled NL query → expected filter set.
- Database: Postgres + pgvector via `docker compose`, on host port **5433** (5432 is taken by a local
  Postgres.app). Tests use a separate `redwood_test` database that they wipe.

Schema changes go in a new `db/migrations/NNNN_name.sql` file; never edit an applied migration.
Prerequisites: only hard requirements count — `recommended` means "no prerequisites" for filtering.
The calendar deliberately shows **no conflict UI** (overlaps are visible on the grid). The conflict
checker (`core/schedule.py`, `POST /api/schedule/check`) is for suggestions; the calendar only uses it
for the unit total. Suggestions (`core/suggest.py`, `POST /api/schedule/suggest`) only ever offer
options that pass the checker; the AI assistant will reuse them.
AI chat (`api/chat.py`): Claude acts only through the 4 tools in `TOOLS`; calendar changes are proposals that
need the student's Apply click. Conflicts are checked **only when the student asks for a fit** (decision
2026-12-04, replacing the spec's "every change" rule), and then only conflicts the change *introduces*
count, never overlaps the plan already had (`core.suggest.new_conflicts`). Don't add tools without review.
AI search (`api/nl_search.py`): Claude fills in `ParsedQuery` only; `to_filters` validates it into `SearchFilters`.
Tests use a fake parser and must never call the real API. AI search: expand topic words into keywords for `SearchFilters.query`; ignore taste words ("fun",
"easy") silently, with no UI note. Ranking by them needs student reviews (README → Future work).
Profile (`api/profile.py`): major (picked from the Bulletin's majors, loaded by `ingest/bulletin_contacts.py`
with each department's Contact Us details), track, honors, graduation quarter. The chat reads it from
the database (never from the request), with typed text quoted. "Find a named contact" (`api/contact_finder.py`,
approved 2026-12-07) is a separate Claude call whose only web tools are search/fetch limited to stanford.edu; a
contact is kept only if the server itself finds its name and email on the cited stanford.edu page.
Sign-in (`api/auth.py`): Google ID token → our own random session key sent as `Authorization: Bearer`
(website and API are on different sites, so no cookies); only its hash is stored. Saved calendars
(`api/plans.py`) store section refs and busy times; details are rebuilt from the catalog on load.
Catalog data is refreshed manually (no nightly job); derived fields are recomputed only when a
description changes.

## Rules that must not be broken

- **The LLM never decides schedule validity.** Conflicts and unit totals come from `core/` only.
- **The LLM never states course facts.** Claude emits tool calls; the backend runs them against the DB.
  Course IDs in replies that aren't in the DB are stripped server-side. UI renders course data from DB rows.
- **SQL is always parameterized.** Never build a query string from LLM output or user text.
- Claude may only call tools on the explicit whitelist registered in `api/`.
- Secrets live only in `.env` (gitignored). Never paste keys into code, prompts, or fixtures.
- Tests use the frozen fixture snapshot, never the live ExploreCourses site.
- Every API route except health and sign-in requires a signed-in session (`signed_in` router in
  `api/main.py`); only verified stanford.edu Google accounts get one. Tests never call Google.

## Edit with review only

Do not change these without flagging it to the human first: `core/`, `.github/workflows/`,
`.pre-commit-config.yaml`.

## Commands

```sh
make setup      # uv sync, pnpm install, install git hooks
make db         # start Postgres (needs Docker running); required for `make check`
make migrate    # apply pending schema migrations
make seed       # load the test snapshot into the local DB (seed-full: the whole downloaded catalog)
make fetch      # download this year's catalog into data/raw (gitignored, ~5 min)
make fixture    # rebuild the test snapshot in ingest/fixtures from data/raw
make api        # FastAPI on :8000
make web        # Vite on :5173
make check      # lint + typecheck + tests (what CI runs)
make eval       # AI search accuracy test: calls the real Claude API (~1¢); run after changing prompts or filters
make eval-chat  # chat scenarios + grounding check (real API, a few cents; needs make seed-full)
```

Single checks: `uv run pytest`, `uv run ruff check .`, `uv run mypy`, `cd web && pnpm test|lint|typecheck`.

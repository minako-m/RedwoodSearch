# RedwoodSearch
AI Assistant for Stanford's ExploreCourses and other course search flow, and aggregator of other data

**Live site:** https://redwoodsearch.onrender.com (sign in with a stanford.edu Google account; the free
server sleeps when idle, so the first load can take about a minute)

## Local setup

Requires [uv](https://docs.astral.sh/uv/), Node 22+ with pnpm, and Docker.

```sh
cp .env.example .env
make setup
make db     # Postgres + pgvector on :5433
make seed   # load the test snapshot (make seed-full: the whole downloaded catalog)
make api    # http://localhost:8000/api/health
make web    # http://localhost:5173
```

Run `make check` before pushing; CI runs the same lint, typecheck, and tests.

### Sign-in (stanford.edu Google accounts only)

Everything except the landing page needs sign-in. To set it up (once, any Google account can own it):

1. In [Google Cloud Console](https://console.cloud.google.com/), create a project.
2. **APIs & Services → OAuth consent screen**: user type **External**; app name RedwoodSearch; scopes
   only the defaults (email, profile, openid). Then **Publish app**, or only listed test users can sign in.
3. **Credentials → Create credentials → OAuth client ID**, type **Web application**. Authorized
   JavaScript origins: `http://localhost:5173` and `http://localhost` (later, the deployed site).
   No redirect URIs or client secret are needed.
4. Put the client ID in `.env` as `GOOGLE_CLIENT_ID=...` and restart `make api`. It isn't secret; the
   website reads it from `GET /api/auth/config`.

The server accepts only verified accounts in the stanford.edu Google organization. Tests use a fake
token checker and never call Google.

### AI search

The AI assistant uses Claude Haiku 5.5. It can search and propose calendar changes ("remove X and add
Y to my winter schedule"); a change is only applied when the student clicks Apply. Conflicts are checked
when the student asks for things to fit, and only new conflicts count. Put your key in `.env` (`ANTHROPIC_API_KEY=...`; it's
gitignored) and set a monthly spend limit on it in the Anthropic Console. The regular tests never call
Claude. `make eval` runs the accuracy test (76 questions, including follow-ups, against the real API, ~1¢, target ≥ 90%); run
it after changing Claude's instructions or the search filters. `make eval-chat` runs 17 calendar-chat
scenarios and checks every course code, time, and unit count in the replies against the database (needs
`make seed-full`; a few cents).

## Future work

- **Taste words in AI search.** Requests like "fun classes about children" mix a topic ("children") with
  taste words ("fun", "easy", "interesting", "light workload"). The AI search expands topic words into
  related keywords (`children OR child OR childhood OR kids ...`).
  Taste words are currently **ignored**: they can't be
  expressed as catalog filters, and used as keywords they match arbitrary descriptions. Ranking by them
  should come from **student reviews and ratings**, which are not part of this demo.

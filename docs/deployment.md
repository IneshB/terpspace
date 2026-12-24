# Deployment

Nothing is deployed yet. These steps need accounts that only the repository owner can create.
Check each provider's current free-tier limits first.

You need four things: a PostgreSQL database, a host for the API, a host for the website, and one
GitHub secret for the daily refresh.

## 1. Database (Neon or Supabase)

1. Create a PostgreSQL 16 or newer project in a US East region.
2. Copy its connection string. If a direct and a pooled string are offered, use the direct one, or
   the session pooler on IPv4-only hosts. Transaction pooling isn't tested here.
3. Create the tables and load the schedule from your machine:

   ```bash
   cd backend
   export DATABASE_URL='<connection string>'
   uv run alembic upgrade head
   uv run python -m app.cli ingest
   ```

`postgres://` and `postgresql://` strings both work. Keep `sslmode=require` if it is included.

## 2. API (any host that runs a container, such as Render, Railway or Fly.io)

Deploy `backend/` with its `Dockerfile`. The container listens on `$PORT`, or 8000.

| Variable | Value |
|---|---|
| `DATABASE_URL` | The connection string (secret) |
| `TERPSPACE_CORS_ORIGINS` | The website's address, such as `https://terpspace.example` |
| `TERPSPACE_TERM` | `202701` |

Set the health check path to `/health`. Don't set `TERPSPACE_FIXED_NOW`: it freezes the clock.

## 3. Website (Vercel)

1. Import the GitHub repository and set the root directory to `frontend`.
2. Set `NEXT_PUBLIC_API_BASE_URL` to the API's public address. It is built into the site, so
   redeploy after changing it.
3. Add the final website address to `TERPSPACE_CORS_ORIGINS` on the API.

## 4. Daily refresh (GitHub Actions)

In the repository, open **Settings, Secrets and variables, Actions**.

- Secret `DATABASE_URL` (required): the connection string.
- Variable `TERPSPACE_TERM` (optional): defaults to `202701`.

After an update that adds a migration, run `uv run alembic upgrade head` against the database before
deploying the API. The refresh workflow also does this each time it runs.

`Refresh schedule` runs daily at 09:23 UTC, and can be started from the Actions tab. To change the
time, edit the cron line in `.github/workflows/ingest.yml`. Without the secret it skips and leaves
a warning.

A failed refresh keeps the existing schedule and fails the workflow. GitHub emails the person who
last edited the schedule if their Actions notifications are on. GitHub also pauses scheduled
workflows in public repositories after 60 days without activity. The site shows a notice once
data is older than `TERPSPACE_STALE_AFTER_HOURS` (48 by default).

## 5. Check it

- `<api>/health` returns `{"status":"ok"}`.
- `<api>/api/v1/metadata` shows `is_demo: false`, `is_stale: false` and a recent `data_as_of`.
- The website lists rooms for a class day, for example `/?date=2027-02-03&time=10:30`.
- The website works on a real phone. Add it to the home screen on an iPhone and an Android phone,
  then check the icon, the status bar colour, that no browser bars show, and that reopening it later
  loads a fresh list.

## New term

1. Add the term's dates and exceptions to `backend/app/data/calendar.json` from the
   [Provost calendar](https://provost.umd.edu/calendar).
2. Recheck `backend/app/data/hours.json` against its source pages.
3. Change `TERPSPACE_TERM` on the API and in GitHub, then run the refresh.

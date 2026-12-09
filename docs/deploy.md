# Deploying the public demo

A step-by-step runbook. You click through three websites (Neon, Render, Vercel) and type a few
commands in the terminal. Nothing here needs code changes.

How the pieces fit:

```
browser ──> Vercel (the dashboard, frontend/)
              │  calls VITE_API_BASE_URL
              v
            Render (the API, one Docker container built from backend/Dockerfile)
              │  DATABASE_URL
              v
            Neon (PostgreSQL)  <── GitHub Actions resets it every night (DEMO_DATABASE_URL)
```

**The database URL is a password.** Paste it only into the Neon, Render and GitHub screens named
below. Never into a file, a commit, a chat or a screenshot.

## 1. Neon: the database

1. Sign in at neon.tech and create a project. Region: **AWS Asia Pacific (Singapore)**, the same
   region as the Render service. Plan: Free.
2. On the project dashboard, click **Connect**. Turn **Connection pooling off**, so the host name
   has no `-pooler` in it. (The API keeps its own few connections, and the live queue planned for
   Phase 7 needs a direct connection.)
3. Copy the connection string. It looks like
   `postgresql://neondb_owner:…@ep-something.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require`.
   Paste it exactly as it is in steps 2 and 3; the app converts it for its drivers itself.

## 2. GitHub: the nightly reset secret

The reset workflow (`.github/workflows/demo-reset.yml`) runs every night at 03:00 IST. It brings
the schema up to date, deletes every request, dispatch, feedback and correction, and puts back the
33 demo resources. It also creates the tables on an empty database, so it is how the Neon database
gets its tables and data the first time.

1. In the terminal, from the repository folder:

   ```bash
   gh secret set DEMO_DATABASE_URL
   ```

   It asks `? Paste your secret`. Paste the Neon string and press Enter. Nothing is shown and
   nothing is saved in a file.
2. Run the reset once by hand (see section 7). The log shows `Resetting the demo database at
   host=ep-… database=neondb`, then the migrations, then `Done`.

Without the secret the workflow still runs each night, prints "DEMO_DATABASE_URL is not set" and
does nothing.

## 3. Render: the API

1. Sign in at render.com with GitHub, and allow it to see the `SamarthanSathi` repository.
2. Click **New** → **Blueprint**, pick the repository and the `main` branch. Render reads
   `render.yaml` and shows one web service, `samarthansathi-api` (free, Docker, Singapore).
3. It asks for **DATABASE_URL**: paste the Neon string. The other settings come from `render.yaml`.
4. Click **Apply**. The first build takes several minutes (it installs spaCy and its model). When
   the service says **Live**, note its address, e.g. `https://samarthansathi-api.onrender.com`.

Later pushes to `main` deploy by themselves once CI is green. On each start, the container brings
the database schema up to date before it serves anything (ADR 0022).

To change the database URL later: Render → the service → **Environment** → edit `DATABASE_URL` →
**Save, rebuild and deploy**.

## 4. Check /health

Open `https://<your-render-address>/health` in a browser. Expected:

```json
{"status":"healthy","dependencies":{"spacy":"loaded","database":"connected"}}
```

`503` with `"Unhealthy: database"` means the API can't reach Neon: check `DATABASE_URL` in Render.
Render's own logs (the service → **Logs**) show the cause; the response never does.

For the whole flow at once (it adds one demo request, which the nightly reset removes):

```bash
backend/scripts/smoke.sh https://<your-render-address>
```

## 5. Vercel: the dashboard

1. Sign in at vercel.com with GitHub, click **Add New** → **Project**, import the repository.
2. **Root Directory:** `frontend`. Framework: Vite (detected).
3. Under **Environment Variables** add `VITE_API_BASE_URL` =
   `https://<your-render-address>/api/v1` (with `/api/v1`, no slash at the end). The dashboard's
   health check is worked out from it (`/health` on the same server).
4. Click **Deploy**, and note the address, e.g. `https://samarthansathi.vercel.app`.

The value is built into the page, so after changing `VITE_API_BASE_URL` click **Redeploy** in
Vercel. `frontend/vercel.json` sends every path to the app, so refreshing `/dashboard` works.

## 6. CORS_ORIGINS: let the dashboard call the API

Browsers only let the dashboard call the API if the API lists the dashboard's address.

1. Render → the service → **Environment** → `CORS_ORIGINS` → set it to a JSON list of the exact
   addresses, with `https://` and no slash at the end:

   ```
   ["https://samarthansathi.vercel.app"]
   ```

   Add the krishcodes.dev subdomain to the list once it points at Vercel, e.g.
   `["https://samarthansathi.vercel.app", "https://sathi.krishcodes.dev"]`.
2. **Save, rebuild and deploy.**
3. Also replace the placeholder in `render.yaml` with the same list (a one-line change, done in the
   next session): a Blueprint sync puts back whatever `render.yaml` says.

If the dashboard says "Cannot reach server" but `/health` works in the browser, `CORS_ORIGINS` is
the usual cause.

## 7. Run the reset by hand

Either: GitHub → **Actions** → **Demo reset** → **Run workflow** → **Run workflow**.
Or, in the terminal:

```bash
gh workflow run demo-reset.yml
gh run watch
```

(It can only be run by hand once the workflow is on `main`.)

The reset script refuses to touch anything unless `DEMO_RESET_CONFIRM=yes` is set, which only the
workflow does, and it prints the host and database name (never the password) before it starts.

## 8. Cold starts

Render's free plan stops the API after **15 minutes** with no visitors. The next visitor waits
about **a minute** while it starts again (loading spaCy, checking migrations). During that minute
the dashboard may show "Request timeout" or "Cannot reach server"; a refresh after a minute works.
Neon also sleeps when idle and wakes in under a second. Before a demo or an interview, open
`/health` a minute early.

## 9. Optional: check the rate limits after the first deploy

The API allows each visitor 30 previews a minute. This checks that it tells visitors apart
correctly behind Render's proxy (ADR 0023). It only previews, so it stores nothing.

```bash
API=https://<your-render-address>/api/v1
for i in $(seq 31); do
  curl -s -o /dev/null -w "%{http_code}\n" -X POST "$API/requests/preview" \
    -H 'Content-Type: application/json' -H 'X-Forwarded-For: 1.2.3.4' \
    -d '{"raw_text": "Need water at Bandra Station"}'
done | sort | uniq -c
```

Expected: `30 200` and `1 429`. Then, within the same minute:

- the same command once more **without** the `-H 'X-Forwarded-For: 1.2.3.4'` line: still `429`
  (a made-up header didn't buy a fresh allowance);
- the preview from your phone on mobile data (open the dashboard and analyse a message): works.

If the phone is refused too, every visitor is being counted as one: tell Claude, and send the
output above.

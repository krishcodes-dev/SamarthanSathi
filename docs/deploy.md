# Deploying the public demo

A step-by-step runbook. You click through four websites (Neon, Render, Namecheap, Vercel) and type
a few commands in the terminal. Nothing here needs code changes. It was followed for the live demo
on 2026-12-09; the notes marked **From the real deploy** are what that run taught.

The live addresses:

| What | Address |
|---|---|
| Dashboard (Vercel project `samarthan-sathi`) | https://samarthansathi.krishcodes.dev |
| API (Render service `samarthansathi-api`, Free, Singapore) | https://api.samarthansathi.krishcodes.dev |
| The same API, Render's own address | https://samarthansathi-api.onrender.com |
| Database | Neon Free, AWS Asia Pacific (Singapore), direct (unpooled) connection |

How the pieces fit:

```
browser ──> Vercel: https://samarthansathi.krishcodes.dev (the dashboard, frontend/)
              │  calls VITE_API_BASE_URL
              v
            Render: https://api.samarthansathi.krishcodes.dev (the API, backend/Dockerfile)
              │  DATABASE_URL
              v
            Neon (PostgreSQL)  <── GitHub Actions resets it every night (DEMO_DATABASE_URL)
```

**The database URL is a password.** Paste it only into the Neon, Render and GitHub screens named
below. Never into a file, a commit, a chat or a screenshot.

## 1. Neon: the database

1. Sign in at neon.tech and create a project. Region: **AWS Asia Pacific (Singapore)**, the same
   region as the Render service. Plan: Free.

   **From the real deploy:** Neon's onboarding offers a Claude Code prompt that runs `neon init`.
   Don't use it: it writes the connection string into the repository's files. Choose **Just give
   me the connection strings** instead, and take `DATABASE_URL` (the direct one), not
   `DATABASE_URL_POOLED`.
2. On the project dashboard, click **Connect**. Turn **Connection pooling off**, so the host name
   has no `-pooler` in it. (The API keeps its own few connections, and `LISTEN/NOTIFY`, the way
   live updates would reach more than one instance (ADR 0028), needs a direct connection.)
3. Copy the connection string. It looks like
   `postgresql://neondb_owner:…@ep-something.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require`.
   Paste it exactly as it is in steps 2 and 3; the app converts it for its drivers itself, and
   turns `sslmode=require` into full verification of Neon's certificate and host name (ADR 0029):
   no need to edit it to `verify-full`.

## 2. GitHub: the nightly reset secret

The reset workflow (`.github/workflows/demo-reset.yml`) is scheduled every night at 02:47 IST, with a
backup run at 04:13 IST (see section 8 for why there are two, why they start hours late, and why a
scheduled run skips if a reset finished in the last 12 hours). It brings
the schema up to date, deletes every request, dispatch, feedback and correction, and puts back the
33 demo resources. It also creates the tables on an empty database, so it is how the Neon database
gets its tables and data the first time.

1. Create the environment the workflow reads it from: GitHub → the repository → **Settings** →
   **Environments** → **New environment**, named `demo`. Under **Deployment branches and tags**
   choose **Selected branches and tags** and add `main`, so only main's workflow can read the
   secret. Then, in the terminal, from the repository folder:

   ```bash
   gh secret set DEMO_DATABASE_URL --env demo
   ```

   Type exactly that, with nothing after it. It asks `? Paste your secret`. Paste the Neon string
   and press Enter. Nothing is shown and nothing is saved in a file.

   **From the real deploy:** don't put the URL on the command line (`gh secret set NAME --body …`
   or `gh secret set NAME postgresql://…`). In zsh the `?` and `&` in the URL break the command,
   and the attempt leaves the password in your shell history. If that happens, treat the password
   as leaked: Neon → the project → **Roles** → `neondb_owner` → **Reset password**, then paste the
   new connection string into Render (section 3) and into this secret again.
2. Run the reset once by hand (see section 8). The log shows `Resetting the demo database at
   host=ep-… database=neondb`, then the migrations, then `Done`.

Without the secret the nightly run fails with "DEMO_DATABASE_URL is empty", so a lost secret shows up
as a red run instead of a quiet one. In a fork, which has no demo database, it prints a notice and
does nothing.

## 3. Render: the API

1. Sign in at render.com with GitHub, and allow it to see the `SamarthanSathi` repository.
2. Click **New** → **Blueprint**, pick the repository and the `main` branch. Render reads
   `render.yaml` and shows one web service, `samarthansathi-api` (free, Docker, Singapore), with
   the custom domain `api.samarthansathi.krishcodes.dev`.
3. It asks for **DATABASE_URL**: paste the Neon string. The other settings come from `render.yaml`.
4. Click **Apply**. The first build takes several minutes (it installs spaCy and its model). Wait
   until the service says **Live**.

Later pushes to `main` deploy by themselves once CI is green. On each start, the container brings
the database schema up to date before it serves anything (ADR 0022).

**From the real deploy: the Blueprint auto-syncs** (Blueprint → **Settings** → **Auto Sync: Yes**,
Render's default). A change to `render.yaml` on `main` (an environment value, the health check
path, the domain) applies by itself. **Manual sync** on the Blueprint page is a button that forces a
sync now; it isn't needed.

To change the database URL later: Render → the service → **Environment** → edit `DATABASE_URL` →
**Save, rebuild and deploy**.

### Before Phase 7A merges: set JWT_SECRET

The API signs its login tokens with `JWT_SECRET`, and in production it refuses to start without
one. If the merge deploys before the secret is set, the new version never starts and Render keeps
serving the old one, but the dashboard (deployed by Vercel) would then call login routes that
don't exist yet. So set it first:

1. In a terminal on your own machine, run:
   `python -c "import secrets; print(secrets.token_urlsafe(48))"`
2. Copy the line it prints and paste it **straight into Render**: the service → **Environment** →
   **Add Environment Variable** → key `JWT_SECRET`, value the pasted line → **Save changes**.
   Never paste it into a chat, an issue, a commit or any file. `render.yaml` lists the key with
   `sync: false`, so the value lives only in Render.
3. Close the terminal (or clear it), so the secret isn't left on screen.
4. Merge the PR. Once CI is green, Render deploys, and the Logs show the app starting.

To rotate the secret later, set a new value the same way. Every signed-in user then has to sign
in again within 15 minutes (their access tokens stop verifying; their refresh cookies still work,
so the dashboard usually recovers by itself).

### Phase 8B: turn on the Telegram bot

The bot is @samarthansathi_bot (https://t.me/samarthansathi_bot). Until both values below are
set, the webhook answers 404 and nothing is sent; the rest of the API works the same.
`render.yaml` already sets `PUBLIC_API_URL` (`https://api.samarthansathi.krishcodes.dev`) and
lists `TELEGRAM_BOT_TOKEN` and `TELEGRAM_WEBHOOK_SECRET` with `sync: false`.

**The bot token is a password.** Anyone with it can read and send as the bot. Paste it only into
Render, never into a file, a commit, a chat or a screenshot. If it leaks, @BotFather →
`/revoke` gives a new one.

1. Generate the webhook secret on your Mac (Telegram accepts letters, digits, `_` and `-`; the
   API wants 32 or more):
   `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`
2. Render → the service → **Environment** → **Add Environment Variable**:
   - `TELEGRAM_WEBHOOK_SECRET`: the line from step 1;
   - `TELEGRAM_BOT_TOKEN`: the token @BotFather gave you (`/mybots` → the bot → **API Token**).
   Then **Save, rebuild and deploy** and wait until the service is **Live**. Set both in one save:
   production refuses to start with only one, and Render keeps the old version running if so.
3. Render → **Logs**: within a few seconds of the start, a line with
   `Telegram webhook registered at https://api.samarthansathi.krishcodes.dev/api/v1/channels/telegram/webhook`.
   A failure says `Telegram webhook not registered:` and Telegram's reason; the token is never in
   the logs.
4. On your phone, open https://t.me/samarthansathi_bot:
   - `/start`: the help, ending with the demo notice and "call 112";
   - a made-up report, e.g. "Need 3 ambulances at Bandra Station": a reply with a code like
     `K7M2-9QXA` (the first after a sleep can take about a minute);
   - `/status`: the report and "Received, waiting for a dispatcher.";
   - sign in to the dashboard as the demo dispatcher, find the card (it has a **Telegram**
     badge) and dispatch to it: the bot sends "Report K7M2-9QXA: Help is on the way.";
   - the request page's "Messages to the reporter" lists both as **Sent**.

To rotate the secret, set a new value and deploy: the startup registers the new one. Removing
both values and deploying turns the bot off (the webhook stays registered at Telegram and gets
404s; @BotFather or `deleteWebhook` clears it).

### Phase 8C: turn on WhatsApp

WhatsApp runs on Meta's free test number, in its own Meta app and business portfolio. Only the 5
phones on the test number's list can message it, so there is no public link. Until all four
values below are set, both WhatsApp webhook routes answer 404 and nothing is sent.

**Not part of the live demo.** These steps were followed on 12 December 2026 and the channel
worked end to end. Meta has since restricted the test account until a business is verified, so
the steps can't be repeated until that is done.

**The access token and the app secret are passwords.** Paste them only into Render, never into a
file, a commit, a chat or a screenshot. Use a system user's token (Business settings → Users →
System users → Generate token, with `whatsapp_business_messaging` and
`whatsapp_business_management`), not the dashboard's temporary token, which expires within a day.

You need four values:

| Render key | Where it comes from |
|---|---|
| `WHATSAPP_ACCESS_TOKEN` | the system user's token |
| `WHATSAPP_APP_SECRET` | Meta app dashboard → App settings → Basic → App secret (Show) |
| `WHATSAPP_VERIFY_TOKEN` | you make it up: step 1 |
| `WHATSAPP_PHONE_NUMBER_ID` | Meta app dashboard → WhatsApp → API Setup → Phone number ID (a number, not the phone number) |

1. On your Mac, generate the verify token:
   `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`
   Keep the line it prints for steps 2 and 3, then close the terminal.
2. Render → the service → **Environment** → add all four keys above in **one** save → **Save,
   rebuild and deploy**. Wait until the service is **Live**. Production refuses to start with some
   and not others; Render then keeps the old version running.
3. Meta app dashboard → **WhatsApp** → **Configuration** → **Webhook** → **Edit**:
   - **Callback URL**: `https://api.samarthansathi.krishcodes.dev/api/v1/channels/whatsapp/webhook`
   - **Verify token**: the line from step 1.
   - Click **Verify and save**. Meta calls the URL once; if it says it couldn't validate, check
     that the deploy in step 2 is live and the verify token matches exactly.
   - Under **Webhook fields**, click **Subscribe** next to **messages**.
4. From your phone (it must be on the test number's list: WhatsApp → API Setup → To → Manage
   phone number list):
   - send the test number a made-up report, e.g. "Need 3 ambulances at Bandra Station": a reply
     with a code (the first after a sleep can take about a minute);
   - send `status`: the report and "Received, waiting for a dispatcher.";
   - sign in to the dashboard as the demo dispatcher, find the card (it has a **WhatsApp** badge)
     and dispatch to it: you receive "Report <code>: Help is on the way.";
   - the request page's "Messages to the reporter" lists both as **Sent** (Meta accepted them).

If a message shows "Not sent: This number isn't on the test number's list.", add the phone in
API Setup. "Outside WhatsApp's 24-hour reply window." means the reporter last wrote more than a
day ago; a new message from them reopens it. To turn WhatsApp off, delete the four values and
deploy, and remove the callback URL in Meta's dashboard.

## 4. Namecheap: how to add a CNAME record

The two addresses are subdomains of krishcodes.dev, whose DNS is at Namecheap (BasicDNS). Each
needs one CNAME record; nothing else at Namecheap changes. Sections 5 and 6 tell you which record
to add when.

1. Sign in at namecheap.com → **Domain List** → **Manage** next to krishcodes.dev → the
   **Advanced DNS** tab.
2. Under **Host Records**, click **Add New Record** → **CNAME Record**.
3. **Host:** only the part before `krishcodes.dev`. Namecheap adds `.krishcodes.dev` itself, so
   typing the whole name would create `api.samarthansathi.krishcodes.dev.krishcodes.dev`.
4. **Value:** paste the target exactly as the Render or Vercel dashboard shows it. Each dashboard
   gives its own; don't reuse one from this page or from memory.
5. **TTL:** Automatic. Click the green tick to save.

## 5. The API's address: api.samarthansathi.krishcodes.dev

Do this before the dashboard (section 6): the dashboard is built with this address in it.

1. Render → the service → **Settings** → **Custom Domains**. It lists
   `api.samarthansathi.krishcodes.dev` and the CNAME target to point it at. Copy the target.
2. At Namecheap (section 4), add a CNAME record: Host `api.samarthansathi`, Value the target from
   Render.
3. Back in Render, click **Verify** next to the domain. DNS can take from a minute to an hour; if
   it fails, wait and click again. Once verified, Render issues the HTTPS certificate (a few
   minutes more). Wait until it shows the certificate as issued.
4. Open https://api.samarthansathi.krishcodes.dev/health in a browser. Expected:

   ```json
   {"status":"healthy","dependencies":{"spacy":"loaded","database":"connected"}}
   ```

`503` with `"Unhealthy: database"` means the API can't reach Neon: check `DATABASE_URL` in Render.
Render's own logs (the service → **Logs**) show the cause; the response never does. A browser
certificate warning means the certificate isn't issued yet: wait a few minutes.

For the whole flow at once (it adds one demo request, which the nightly reset removes):

```bash
backend/scripts/smoke.sh https://api.samarthansathi.krishcodes.dev
```

The `….onrender.com` address Render also gives the service keeps working, but the dashboard uses
the krishcodes.dev one (ADR 0022 says why).

## 6. Vercel: the dashboard at samarthansathi.krishcodes.dev

**Which Vercel project.** A Vercel project called `samarthan-sathi` is already connected to this
repository: PRs get a "Vercel" check from it. **From the real deploy:** that project was reused
(Root Directory set to `frontend`, the variable added, redeployed), so the delete-the-old-project
branch below didn't apply. To check it for a fresh setup, sign in at vercel.com with GitHub as
**krishcodes-dev** and look at the project list:

- **`samarthan-sathi` is listed:** use it. Open it → **Settings**: set **Root Directory** to
  `frontend` (step 2) and add the variable (step 3), then carry on from step 4 (redeploy rather
  than deploy).
- **It isn't listed:** it belongs to the older **ethancodes-6969** account. Create a new project
  from this repository (steps 1–8 below). Once the new project serves
  samarthansathi.krishcodes.dev (step 8), sign out, sign in to vercel.com as ethancodes-6969, open
  `samarthan-sathi` → **Settings** → **Delete Project**, so PRs stop getting a second Vercel check.

1. Click **Add New** → **Project**, import the repository.
2. **Root Directory:** `frontend`. Framework: Vite (detected).
3. Under **Environment Variables** add `VITE_API_BASE_URL` with the value

   ```
   https://api.samarthansathi.krishcodes.dev/api/v1
   ```

   With `/api/v1` and no slash at the end: the dashboard adds paths such as `/requests/queue` to
   it. Its health check is worked out from it (`/health` on the same server).
4. Click **Deploy** and wait for it to finish.
5. Project → **Settings** → **Domains** → add `samarthansathi.krishcodes.dev` (for Production).
   Vercel shows the CNAME target for it. Copy it.
6. At Namecheap (section 4), add a CNAME record: Host `samarthansathi`, Value the target from
   Vercel.
7. Back in Vercel's **Domains** page, click **Refresh** / **Verify** until the domain shows as valid;
   Vercel then issues its HTTPS certificate.
8. Open https://samarthansathi.krishcodes.dev/dashboard. The queue should load.

Until the domain is verified, the `….vercel.app` address Vercel gives the project loads the page
but shows API errors ("Cannot reach server"). That's expected: CORS lets only
https://samarthansathi.krishcodes.dev call the API. Use the krishcodes.dev address.

**Vite builds `VITE_API_BASE_URL` into the page.** Changing it in Vercel does nothing until a new
build: after setting or changing it, go to **Deployments** → the latest one → **⋯** →
**Redeploy**. `frontend/vercel.json` sends every path to the app, so refreshing `/dashboard` works.

## 7. CORS_ORIGINS: let the dashboard call the API

Browsers only let the dashboard call the API if the API lists the dashboard's address.
`render.yaml` already sets `CORS_ORIGINS` to `["https://samarthansathi.krishcodes.dev"]`, so
there is nothing to do. If the dashboard's address ever changes, change that line in `render.yaml`
(a JSON list of exact addresses, `https://` and no slash at the end), merge it, then run **Manual
sync** on the Blueprint (section 3). A value typed in Render's dashboard is put back by the next
Blueprint sync.

If the dashboard says "Cannot reach server" but `/health` works in the browser, `CORS_ORIGINS` is
the usual cause.

## 8. Run the reset by hand

Either: GitHub → **Actions** → **Demo reset** → **Run workflow** → **Run workflow**.
Or, in the terminal:

```bash
gh workflow run demo-reset.yml
gh run watch
```

(It can only be run by hand once the workflow is on `main`.)

The reset ends with six sample reports in the queue, made by the normal intake (ADR 0039); each
place is in the local gazetteer, so the reset sends nothing to the geocoder.

**After a deploy that adds seeded rows** (demo accounts, providers, anything `seed_resources.py`
creates), run the reset by hand before using them. The container runs the migrations when it
starts, not the seed, so a new table is there but empty until a reset fills it. Phase 7A's deploy
showed it: the demo logins answered "Wrong email or password" until the reset seeded the accounts.

**If the morning queue still shows yesterday's requests**, run the reset by hand. GitHub runs
schedules best-effort: they can start hours late or not at all. The first scheduled run started
12 hours late and the next night's never ran. From 10 to 16 December 2026 every scheduled run
started 11 to 18 hours late, between 14:39 and 21:43 IST, in the Indian afternoon or evening: on
16 December at 15:01 and 15:27 IST, after a run by hand at 14:23. The two nightly slots (02:47 and
04:13 IST) make a missed night unlikely, not impossible. GitHub → **Actions** → **Demo reset**
shows whether a `schedule` run happened last night.

**A scheduled run skips when a complete reset finished in the last 12 hours.** Starting that late,
the two slots used to wipe the demo twice in an afternoon, and again after a reset by hand. So, on
`schedule` events only, the workflow sets `DEMO_RESET_SKIP_WITHIN_HOURS=12`, and `reset_demo.py`
changes nothing and exits 0 if all six sample reports (`demo-sample-1` … `-6` in
`inbound_messages`) were received in the last 12 hours, by the database's clock. Its log says so,
with the time the last reset finished. Fewer than six means the last reset didn't complete, so it
resets again. A run by hand (`gh workflow run demo-reset.yml`, or **Run workflow**) always resets.

**GitHub turns the nightly schedule off after 60 days with no activity in the repository** (no
pushes, PRs or merges; this is a public repo). To spot it: GitHub → **Actions** → **Demo reset**
shows a banner saying the workflow is disabled, and the last nightly run is old. To turn it back
on:

```bash
gh workflow enable demo-reset.yml
```

or click **Enable workflow** on that page.

The reset script refuses to touch anything unless `DEMO_RESET_CONFIRM=yes` is set, which only the
workflow does, and it prints the host and database name (never the password) before it starts.

## 9. Cold starts

Render's free plan stops the API after **15 minutes** with no visitors. The next visitor waits
while it starts again (loading spaCy, checking migrations). **Measured on 2026-12-11: about 36 s**
from opening the dashboard to the queue, with the waking message showing and no error. The dashboard
handles this: it starts in a "Connecting" state, shows "Waking the server…" when `/health` is slow
or failing, retries for about two and a half minutes, and loads the queue as soon as the API
answers; "Backend unreachable" appears only after the retries run out. The report form says a
submit can take up to a minute after the server has been idle. Neon also sleeps when idle and
wakes in under a second. Before a demo or an interview, open `/health` a minute early.

**Never add an uptime pinger** (UptimeRobot, a cron job hitting `/health`, anything else that
keeps the API awake). Every minute the API is awake, Neon's database is awake too. Neon Free gives
100 CU-hours a month, about 400 hours at 0.25 CU, and a month is about 730 hours: an API kept awake
all month runs them out, and then **Neon suspends the database until the next month**. Render's own health check runs every few seconds while the API is up, so it calls
`/health/live`, which answers without touching the database; `/health` (with its `SELECT 1`) is for
people, the dashboard and `scripts/smoke.sh`. Pointing Render's check at `/health` would keep Neon
awake for as long as the API is.

**How to tell whether something keeps the API awake:**

- **Neon** → the project → **Usage** (or **Billing**): compute hours used this month. A demo that
  only wakes for visitors uses a few hours a week; a figure that climbs by about 24 hours a day
  means something keeps it running.
- **Render** → the service → **Logs**: the API writes one line per request (method, path, status).
  Lines for `GET /health/live` every few seconds are Render's own check and are expected while the
  API is up. The same other request repeating on a schedule (every 5 or 10 minutes, say), around the
  clock, is a pinger or a forgotten tab: find its source and stop it. If the logs show nothing for
  15 minutes, the API should go to sleep.

## 10. Required: check the rate limits after the first deploy

Do this once the API domain works (section 5); it is part of finishing the deploy. The API allows each visitor 30 previews a minute. This checks that it tells visitors apart
correctly behind Render's proxy (ADR 0023). It only previews, so it stores nothing.

```bash
API=https://api.samarthansathi.krishcodes.dev/api/v1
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

**From the real deploy:** with `TRUSTED_PROXY_HOPS=1` the first run gave `31 200`: the limiter was
counting Render's load-balancer addresses, not visitors. A temporary echo route showed the chain
is `[client-sent…, client, Cloudflare edge, Render load balancer]`, so `render.yaml` now sets 3
(ADR 0023 has the evidence). After that change the check gave `30 200`, `1 429`, and both follow-up
requests were refused. If it ever goes back to all 200s, or mixed 200s and 429s after the 31st,
Render's proxy chain has changed: measure it again before changing the number.

**Re-run this check whenever Render changes its proxy setup** (a new load balancer, a CDN added or
removed in front of `onrender.com`). The hop count must match the real chain: if the chain gains a
hop, 3 points at a proxy's address and visitors share buckets; if it loses one, 3 points at an
entry the client wrote, so a forged `X-Forwarded-For` buys a fresh allowance.

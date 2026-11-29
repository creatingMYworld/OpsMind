# OpsMind

A cloud log monitoring, resource visibility and cost-optimization portal for
Google Cloud. It reads application logs out of **Cloud Logging** and metrics out
of **Cloud Monitoring**, and turns them into incidents, error groups, resource
charts, modeled cost and optimization recommendations.

Built by **Team CogniveX** (Team 2) for the Cognizant NPN GCP Hackathon,
**Use Case 2**. This is the deliverable; the application it observes
(CogniKart, a four-service fashion store) is deployed separately and connects
to OpsMind only through Google Cloud's own logging and metrics.

```
CogniKart (4 Cloud Run services) --stdout JSON--> Cloud Logging --+
                                   Cloud Monitoring -------------+--> OpsMind (Cloud Run) --> browser
                                   BigQuery billing export ------+       |-- Vertex AI (Gemini)
                                                                         +-- Firestore
```

## One service, not two

The dashboard is plain HTML, CSS and JavaScript — about 1,200 lines, Chart.js
from a CDN, no npm and no build step — served by the same FastAPI process that
exposes the JSON API.

That is deliberate. The process holding the Cloud Run service account is the
same one serving the page, so **the browser never holds a Google Cloud
credential**. Splitting the UI into its own service would add a second
deployment, CORS between them, and a question about how the browser
authenticates to the API — for no benefit.

## What it shows

| View | Contents |
|---|---|
| Overview | Status strip, ranked "what to do now" queue, key numbers, what is failing, health by service, checkout funnel, today vs yesterday |
| Incidents | Breaching, waiting for confirmation, resolved. Grouped by root cause, with impact (cloud cost and revenue at risk), evidence, trace and an AI explanation |
| Insights | Anomalies against each series' own baseline, incidents with likely cause and next action, failure patterns |
| Services | Health per workload: requests, error rate, latency percentiles, CPU |
| Performance | p50 / p95 / p99, throughput against failures, every route |
| Logs | Live stream with server-side filters (severity, service, status, route, event, search), error groups, a trace across services |
| Resources | CPU, memory, in-flight requests and instance count per service |
| Cost | Modeled spend by driver and service, free-tier position, billed cost, Optimization Center |
| Alerts | Seven editable thresholds, saved so they survive restarts |
| Setup | Platform, project picker with access checks, Google Cloud services in use (click one for its cost) |

## Incidents: detected by rules, closed by people

The evaluator checks seven rules every 5 seconds: 5xx rate, p95 latency,
memory, CPU, log volume, modeled cost increase and checkout success rate.

- **Root cause** follows the blame chain in error logs (gateway -> orders ->
  payments) to the service whose own errors cite no other dependency, and
  shows the citation counts so it can be checked. Alerts with the same root
  cause are shown as one problem.
- **Evidence** (matching entries, before vs during, cost and revenue impact)
  covers the rule window that caused the alert, not just the moment it opened.
- **Lifecycle:** `BREACHING` -> `WAITING FOR CONFIRMATION` (the metric has been
  back within threshold for three checks) -> `RESOLVED` only when a person
  clicks **Mark resolved**. Incidents never close on a timer. **Acknowledge**
  records who is on it. A recovered incident that breaks again reopens.
- **Low traffic** is labelled: a service that stopped receiving requests is
  not read as a service that recovered.
- **Notifications** are pushed on the live stream as incidents open and
  recover, so the bell, the tab title and a small pop-up update within
  seconds, even in a background tab. Pop-ups are deliberately quiet: openings
  only, one card at a time, the same problem at most once in ten minutes,
  and they can be switched off.

## Cost and the Optimization Center

Cost is modeled from measured usage and Google's published list prices
(`pricing/skus.json`); the formula is in [docs/COST_MODEL.md](docs/COST_MODEL.md).
The Optimization Center runs eight checks (memory and CPU right-sizing, idle
services, 4xx waste, DEBUG logging, payment retry amplification, free-tier
pressure, and the cost of failed requests) and shows every one of them with
what it observed, even when nothing needs to change. A saving is shown only
when it can be calculated; otherwise the card says "potential optimization
opportunity".

## Three latency tiers, labelled

Cloud Monitoring samples Cloud Run about once a minute and takes a few more
minutes to expose it; billing export is a day behind. Pretending otherwise would
make the dashboard lie, so every panel says which tier it is on:

| Tier | Latency | Source |
|---|---|---|
| LIVE | 1–5 s | Structured logs and service heartbeats |
| NEAR REAL TIME | 1–5 min | Cloud Monitoring system metrics |
| AUTHORITATIVE | hours–1 day | Cloud Billing export |

## Honesty guarantees

- Live cost is **modeled** — measured usage times Google's published list prices
  — and labelled as such. Billed cost is a separate tier.
- A savings figure appears only when calculated from verified pricing;
  otherwise the recommendation reads "potential optimization opportunity".
- The optional AI explanation narrates evidence and never computes. Every
  number it emits is checked against the evidence bundle, and a deterministic
  fallback always exists.

## Historical data (optional)

Everything above works with no database: Cloud Logging is the durable store and
the portal keeps a bounded in-memory working set. That working set holds
minutes, so it can never answer "is today worse than yesterday?".

Firestore is added for that one job, and nothing else. **Raw logs are never
written to it.** One small document per project per day holds counters and
averages — requests, 4xx/5xx, latency, CPU, memory, instances, log volume, a
cost snapshot and per-service totals — plus one document per incident. A busy
day is a few kilobytes.

It is **off by default** and failure-tolerant by design: the writer runs on its
own thread, every call is wrapped, and if Firestore is unreachable the
dashboard behaves exactly as it did before. With fewer than two days of data
the panel reads "Historical data is being collected" — no day is ever
estimated to fill a gap.

### Turning it on

```bash
gcloud services enable firestore.googleapis.com
```

```bash
gcloud firestore databases create --location=asia-south1 --type=firestore-native
```

```bash
gcloud projects add-iam-policy-binding $PROJECT_ID --member "serviceAccount:$SA_MIND" --role roles/datastore.user --condition=None
```

Then redeploy with `HISTORY_ENABLED=true`. `roles/datastore.user` is the
Firestore role — the product was formerly Cloud Datastore and the role name
never changed.

Read it at `/api/v1/history/compare` and `/api/v1/history/days`, or look at
**Today vs yesterday** on the Overview page.

## Accounts

People sign up, sign in, and manage their profile at `/account`. The access
token is still the root of access: **creating an account needs the token**,
either from the `?token=` link the person arrived on or typed in as an access
code. Open sign-up would hand the project's logs to anyone who found the URL.
After that, signing in is how they come back — no token in a bookmark.

Opening the portal without access lands on `/signin` instead of an error page.
The `?token=` link still opens the product pages, but the dashboard itself
(`/app`, where every Start button goes) needs a signed-in account — with or
without a token. Not signed in, Start goes to sign in first and then on to the
dashboard. The API keeps accepting the token, so scripts need no account.

Accounts live in **Firestore** on Cloud Run, because Cloud Run scales to zero
and forgets memory. Locally they live in memory and the account page says so.
Passwords are hashed with PBKDF2-HMAC-SHA256 (600,000 iterations, per-password
salt); sessions are signed cookies, checked without a database read. Setup is
Steps 1–3 of DEPLOY.md Part 10 — no new environment variable is needed.

## Deploy

See **[DEPLOY.md](DEPLOY.md)**. Unlike the application it watches, OpsMind
**does** need IAM roles — read-only access to logging and monitoring.

### CI/CD

`cloudbuild.yaml` builds the Dockerfile, pushes the image to Artifact Registry
(`cloud-run-source-deploy/opsmind-portal`, tagged with the commit) and deploys
it to Cloud Run. Connect the repository in Cloud Build and add a trigger per
branch (`main` for production, `opsmind-staging` for staging; override
`_SERVICE` on the staging trigger to deploy to a separate service).

The deploy step changes **only the image**. It passes no `--set-env-vars`, so a
deploy can never wipe `DASHBOARD_TOKEN`, `AI_ENABLED` or the read-only service
account. Cloud Build's service account needs `roles/run.admin` and
`roles/iam.serviceAccountUser` on the runtime account; the commands are at the
top of the file.

A fresh instance reads back `LOGS_BACKFILL_MINUTES` (default 180) of Cloud
Logging, so a 3-hour view works straight after a deploy or a scale-to-zero.

## Run locally

The code uses relative imports, so clone into a lowercase directory:

```bash
git clone <this repo> opsmind && cd opsmind
python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt
```

Then from the directory *above* `opsmind`:

```bash
DATA_SOURCE=local PORT=8000 opsmind/.venv/bin/python -m uvicorn opsmind.main:app --port 8000
```

`DATA_SOURCE=local` accepts log entries POSTed to `/internal/ingest` instead of
reading Cloud Logging, so the whole portal works with no GCP project at all.

To fill every view with demo data, run this in a second terminal:

```bash
opsmind/.venv/bin/python opsmind/scripts/demo_data.py 8000
```

It backfills 3 hours of normal CogniKart traffic, then streams live traffic
with a 3-minute payments outage every 10 minutes (first one after 1 minute),
so Incidents, Insights, alerts and the Optimization Center all have data.

## Environment variables

| Variable | Purpose |
|---|---|
| `DATA_SOURCE` | `gcp` reads Cloud Logging and Monitoring; `local` accepts direct ingest |
| `GOOGLE_CLOUD_PROJECT` | Project to read logs and metrics from |
| `GCP_REGION` | Region label |
| `WATCHED_SERVICES` | Cloud Run services to observe. Comma **or semicolon** separated |
| `COGNIKART_GATEWAY_URL` | Only for the Scenario Lab buttons; carries no telemetry |
| `DASHBOARD_TOKEN` | Shared secret gating the dashboard. **Set this** — it can read your logs |
| `AI_ENABLED` | `true` turns on the Gemini explanation. Off by default |
| `LOGS_POLL_INTERVAL_S` | Cloud Logging poll cadence, default 4s |
| `METRICS_POLL_INTERVAL_S` | Cloud Monitoring poll cadence, default 60s |
| `HISTORY_ENABLED` | `true` writes daily rollups to Firestore. Off by default |
| `FIRESTORE_DATABASE` | Firestore database id, default `(default)` |
| `HISTORY_COLLECTION` | Daily rollups collection, default `opsmind_daily` |
| `HISTORY_EVENTS_COLLECTION` | Incident history collection, default `opsmind_incidents` |
| `HISTORY_WRITE_INTERVAL_S` | How often a rollup is written, default 300s |
| `HISTORY_TZ_OFFSET_MINUTES` | Which clock ends the day, default 330 (IST). UTC would roll over at 05:30 local |
| `ACCOUNTS_BACKEND` | Where accounts live: `firestore` (default when `DATA_SOURCE=gcp`) or `memory` (default locally; lost on restart) |
| `ACCOUNTS_COLLECTION` | Firestore collection for accounts, default `opsmind_users` |
| `SESSION_SECRET` | Signs sign-in cookies. Defaults to a value derived from `DASHBOARD_TOKEN`, so rotating the token signs everyone out |
| `AI_MODEL` / `AI_LOCATION` | Gemini model and Vertex AI location, default `gemini-2.5-flash` / `global` |
| `ALERTS_BACKEND` | Where edited thresholds are saved: `firestore` (default when `DATA_SOURCE=gcp`) or `file` (local) |
| `ALERTS_COLLECTION` / `ALERTS_FILE` | Firestore collection (default `opsmind_settings`) or local JSON file for thresholds |
| `LOGS_BACKFILL_MINUTES` | How far back a cold start reads Cloud Logging, default 180 |
| `LOG_BUFFER_SIZE` / `MINUTE_BUCKETS` | Raw lines kept in memory (default 5000) and minutes of per-minute aggregates (default 180) |
| `RULES_EVAL_INTERVAL_S` | Alert rule evaluation cadence, default 5s |
| `BILLING_EXPORT_DATASET` / `BILLING_EXPORT_TABLE` | BigQuery billing export to read billed cost from |

## Team CogniveX

Ranga Arun Kumar · Kuchipudi Yokshith Sai Ram Chowdary · Manish Sakamuri ·
Dareddy Tejeswara Reddy · Makam Sai Jeevan · Vijay Krishna

Faculty guide: Dr Dhanya · Cognizant guide: Vinith Kishoor

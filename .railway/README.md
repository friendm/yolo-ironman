# Railway infrastructure as code

`railway.ts` describes the two Railway services. The `web` service runs the site. The `cron` service runs the daily ingest, the source health check and the digests at 11:00 UTC. Railway does not read this file when it deploys. You apply it from your computer with the Railway CLI, version 5.42.1 or newer.

Variables are left unmanaged (`variables: { managed: false }`), so you still set them in the dashboard. Applying this file never reads, changes or deletes a variable.

## First apply

```sh
railway login
railway link                 # pick the New Pulls project
railway config pull          # check the service names match WEB / CRON in railway.ts
cd .railway && npm install
railway config plan          # must show no "destroy" lines
railway config apply
```

If `plan` refuses because a service still has a Config File path set, run `railway config migrate cutover` and then plan again.

After the first apply:

1. Copy the web service's variables to `cron` with the Raw Editor (DATABASE_URL, DJANGO_SECRET_KEY, SENTRY_DSN, EMAIL_*, ADMIN_EMAILS).
2. Delete `railway.json`, `railway.cron.json` and `railway.backfill.json` from the repo.

## One-off backfill

Don't add a service for this. Run it once from your computer:

```sh
railway run --service cron python manage.py ingest_permits --days 30
```

Or run `/app/.venv/bin/python manage.py ingest_permits --days 30` in the cron service's console. Once the 30-day backfill change is merged, a source's first nightly run backfills 30 days by itself.

# Railway infrastructure as code

`railway.ts` describes the whole Railway project (`innovative-energy`): Postgres, the `tidy-tin` bucket, the website (`yolo-ironman`) and the daily job (`motivated-stillness`: the ingest, the source health check and the digests at 11:00 UTC). It started from `railway config pull`, so every resource on the canvas must stay listed: a resource left out would be planned for deletion. Railway does not read this file when it deploys. You apply it from your computer with the Railway CLI, version 5.42.1 or newer.

Variables are left unmanaged (`variables: { managed: false }`), so you still set them in the dashboard. Applying this file never reads, changes or deletes a variable.

## First apply

```sh
railway login
railway link                 # pick innovative-energy, production
cd .railway && npm install && cd ..
railway config plan          # must say "Using ...\yolo-ironman\.railway\railway.ts" and show no deletions
railway config apply
```

If `plan` refuses because a service still has a Config File path set, run `railway config migrate cutover` and then plan again.

After the first apply:

1. Copy the web service's variables to `motivated-stillness` with the Raw Editor (DATABASE_URL, DJANGO_SECRET_KEY, SENTRY_DSN, EMAIL_*, ADMIN_EMAILS).

The old Config as Code files (`railway.json`, `railway.cron.json`, `railway.backfill.json`) are gone: with a
root `railway.json` present, Railway applied it to every service from this repo, overriding these settings.

## One-off backfill

Don't add a service for this. Run it once from your computer:

```sh
railway run --service motivated-stillness python manage.py ingest_permits --days 30
```

Or run `/app/.venv/bin/python manage.py ingest_permits --days 30` in the cron service's console. A source's first successful run backfills 30 days by itself anyway.

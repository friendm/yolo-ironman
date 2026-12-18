# New Pulls

Scrapes new building permits from public sources across the US and emails them to subscribers: a free weekly
digest carrying sponsor messages, and a paid daily one with full contractor details.

- **`permits/`**: the scrapers, a plain Python package with its own CLI (`python -m permits`).
- **The portal** (Django): sign-up, Stripe subscription, digest settings, and the daily ingest-and-email job.

The list of sources and their status is tracked in the *Metro Atlanta permit sources to scrape* sheet.

Screenshots of every page (desktop and phone) and of a sample digest email are in [`docs/screenshots/`](docs/screenshots/).

## How it fits together

```
cron (daily, 6–7 AM Eastern)
  └─ manage.py ingest_permits   scrapers ──▶ records.Permit (Postgres)
  └─ manage.py send_digests     new permits per subscriber ──▶ email
web
  /signup/ ─▶ /billing/subscribe/ ─▶ Stripe Checkout ─▶ /billing/success/
  /billing/webhook/  ◀── Stripe (keeps billing.Subscription in sync)
  /account/, /digest/settings/, /digest/unsubscribe/<token>/
```

| App | What it holds |
| --- | --- |
| `accounts` | `User`, signs in by email; sign-up, login, password reset |
| `billing` | `Subscription` (Stripe customer, subscription status); Checkout, billing portal, webhook |
| `records` | `Permit`, merged across sources by (jurisdiction, record number), so Gwinnett's Accela and PDF copies of a permit become one; `IngestRun` log; `ingest_permits` |
| `digests` | `DigestPreference` (areas, lead types, keywords, daily/weekly, on/off); plans; `send_digests`; unsubscribe |
| `sponsors` | `Sponsor` and `SponsorDay`; placement in free digests; click tracking; sponsor reports; the Advertise page |

## Plans, public pages and sponsors

| | Free | Pro (Stripe subscription) |
| --- | --- | --- |
| Sign-up | `/free/`: email, area, lead types; no password or card; confirmed by an emailed link | `/signup/`, then Stripe Checkout |
| Digest | Weekly (Mondays), 1 area, every lead type, 150 permits | Daily or weekly, any areas and lead types |
| Contractor | Name | Name, phone, license |
| Sponsors | One message per digest | None |

Free limits are settings: `FREE_FREQUENCY`, `FREE_MAX_AREAS`, `FREE_MAX_TARGETS` (default 0: every lead type),
`FREE_MAX_PERMITS`, `FREE_SHOW_CONTRACTOR_CONTACT`. Free digests only go to confirmed addresses; a paid subscription confirms
the address, so a subscriber who cancels drops to the free digest.

**Lead types** (`permits/leads.py`, `TARGETS`): every permit is tagged with the buyers it's a lead for
(new homes, commercial build-outs, job-site services, HVAC, pools, ...). Subscribers pick lead types;
`python manage.py export_leads --target new_homes --area "City of Atlanta, GA" --days 30 -o leads.csv`
exports outreach lists.

**Public pages** (`records/public.py`): `/permits/` (all areas), `/permits/<state>/<area>/` and
`/permits/<state>/<area>/<lead-type>/` show the last 30 days (street without house number, type, value,
contractor name; no phones), cached for an hour, each with a prefilled free sign-up. `/sitemap.xml` and
`/robots.txt` list them.

**Sponsors** (`sponsors/`): each free digest carries the best-fitting running sponsor (targeted by area or
lead type first, then the one shown least that day). Clicks go through a signed `/s/<token>/` link that
counts and redirects to the sponsor's stored URL; each sponsor has a private report page
(`/sponsors/report/<token>/`, linked in the admin and emailed on payment). The Advertise page
(`/advertise/`) shows the free audience by area and takes orders: a pending `Sponsor`, paid by Stripe
Checkout at `SPONSOR_WEEKLY_PRICE_CENTS` per week, at most `SPONSOR_MAX_PER_SLOT` per area and lead type,
up to `SPONSOR_MAX_WEEKS`. Paid orders email the sponsor and `SPONSOR_REVIEW_EMAIL`; **nothing runs until a
staff member approves it in the admin** (refund from the Stripe dashboard if you reject one).
A digest holds permits **first seen** since the last one was sent (opened in the last 30 days), so late postings
still go out once. If nothing is new, no email is sent. Weekly digests go out on Mondays.

Digests leave out records that aren't building permits (licenses, tree cases, complaints, open-records requests,
impact fees) and Accela "TMP" draft applications. Both are configurable: `DIGEST_EXCLUDE_TYPE_WORDS` and
`DIGEST_INCLUDE_TEMPORARY`. Everything is still stored in the database.

## Sources

| Key | Jurisdiction | How | Status |
| --- | --- | --- | --- |
| `atlanta_accela` | City of Atlanta | Accela Citizen Access search, one day per search | Working, current. Runs daily |
| `gwinnett_accela` | Gwinnett County (unincorporated) | Accela search by commercial permit type, newest first, until past the start date | Working, current. Runs daily. No address in results |
| `atlanta_arcgis` | City of Atlanta | ArcGIS REST query of `Building_Permit_latest` | Working, **historical only** (2022-09-20 to 2026-01-29; the layer stopped updating) |
| `cobb_accela` | Cobb County (unincorporated) | Accela | **Blocked**: requires signing in to search |
| `alpharetta_arcgis` | Alpharetta | The city's open-data ArcGIS layers (Commercial, Residential, Land Disturbance permits) | Working, issued permits, rebuilt daily. Runs daily |
| `johnscreek_arcgis` | Johns Creek | "Building Permits Issued" layer on ArcGIS Online | Working, issue dates only, updated daily. Runs daily |
| `gwinnett_pdf` | Gwinnett County (unincorporated) | Weekly "Building Permits Issued" PDFs | Working, about a week late, with contractor and cost. Runs daily, looking back 21 days |
| `dekalb_pdf` | DeKalb County (unincorporated) | Monthly "Permits Issued" PDFs | Working, 4–6 weeks late, with contractor and value. Runs daily, looking back 75 days. Owner names dropped |
| `dekalb_arcgis` | DeKalb County (unincorporated) | The county GIS server's live permit-application layer (Hansen) | Working, current (about 40 new applications a day). Contractor only when the county marks the contact as one; owner and project names dropped. Same numbers as `dekalb_pdf`, so they merge |
| `fayette_pdf` | Fayette County (unincorporated) | "Permits Issued (Detailed)" PDFs: month to date, re-posted weekly | Working, up to a week late, with contractor, phone and value. Owners and owner-builders dropped |
| `douglas_pdf` | Douglas County (unincorporated) | Monthly "Building Permits with Permit Square Footage" PDFs, read by word position | Working, posted on the 1st for the month before, with contractor, phone, value and parcel |

**Checked and blocked** (details in the sheet's Notes): Sandy Springs and Smyrna (OpenGov, public search
switched off), Brookhaven (Cityworks, login), Roswell (Tyler-hosted EnerGov, firewall rejects scrapers),
Marietta and South Fulton (SagesGov, CAPTCHA), Dunwoody and Decatur (city sites refuse cloud networks),
Mableton (Cloudpermit, login), Fulton County (no online records), Cherokee County (site refuses automated
requests), Forsyth County (publishes counts only, no permit list). Henry and Clayton have no public list
(SagesGov and EnerGov portals). Shovels (an aggregator API) needs an API key.

### PDF reports

`permits/pdfreports.py` downloads each report linked from the county's index page, reads its period
from the text, and keeps the permits issued in the requested window. Lines are split on the report's
own labels ("CONTRACTOR:", "ESTIMATED COST:" ...), so it doesn't depend on column spacing. Each county
layout has its own parser (`FORMATS`). Reports are read newest first, and the scan stops after two that
end before the window.

## Growth features

| Feature | Where | Notes |
| --- | --- | --- |
| Referrals | Account page link (`?ref=CODE`), forward link in every digest | When a referred user first subscribes to Pro, the referrer gets a month: Stripe credit if they pay (`REFERRAL_CREDIT_CENTS`), else `REFERRAL_PRO_DAYS` of Pro. Once per referral. |
| Contractor pages | `/contractors/`, `/contractors/<state>/`, `/contractors/<state>/<name>-<id>/` | 90-day activity, areas, lead types, recent permits (no phones or house numbers). Under 2 permits: noindex. Follow a contractor to get their permits anywhere (free plan: `FREE_MAX_FOLLOWS`). |
| Leaderboards | `/leaderboards/`, `/leaderboards/<state>/<area>/?period=30\|90\|365&type=<lead type>` | Contractors ranked by permits pulled in an area (a county or a city, as the sources cover it), with declared value, main kind of work and movement against the previous period. Filtered views are noindex. |
| Search (SEO) | All public pages | A written summary from each page's own numbers (`records/narrative.py`); schema.org JSON-LD (`records/structured.py`); titles matched to searches; "Updated" dates and `<lastmod>` in the sitemap; similar contractors, other areas and report/leaderboard cross-links. |
| Badges | `/contractors/.../badge/`, `/badges/<id>.png` | A live rank badge for contractors' own sites, linking to their profile (the backlink); neutral when out of the top ten, so embeds never break. |
| Monthly reports | `/reports/`, `/reports/<state>/<area>/<yyyy-mm>/` | Totals and change on the month before, lead types, top 10 contractors, biggest jobs; `card.png` is a 1200x630 share image. |
| Outreach | Admin: Prospects; `import_prospects`, `export_outreach` | Each prospect gets a private sample page (`/sample/<token>/`, noindex) with their area's recent leads, full addresses, contractor names; views and the signup that follows are tracked. `export_outreach -o out.csv --mark-contacted` writes a personalized first email per prospect for an outreach tool. Send it from a separate domain. |

## Privacy

Permit records are public, but many name a homeowner, owner or applicant with their address, phone or
email. `permits/privacy.py` removes those columns from every record's raw data before it is stored or
written by the CLI (contractor, business, architect and engineer columns stay), and no source uses a
person-name column as the permit's name. Migration `records/0003` applied the same rule to stored permits.

## Security

| What | How |
| --- | --- |
| Sign-in lockout | `django-axes`: 5 wrong passwords for one email from one IP locks that pair for 30 minutes (customer and admin sign-in). Locking the pair, not the email alone, means nobody can lock a customer out from elsewhere. Clear a lock with `python manage.py axes_reset_username <email>`. |
| Rate limits | Sign-up: 10 per IP per hour. Password reset: 5 per IP per hour. Counters are kept in a database cache table shared by all web workers. |
| Admin two-factor | `django-otp`: the admin sign-in asks for a 6-digit authenticator code or a one-time backup code. Set one up with `python manage.py setup_admin_2fa <email>` (staff only; running it again replaces the old key and codes). |
| Secret admin URL | The admin is at `/<ADMIN_URL>/`; `/admin/` is a 404. `ADMIN_URL` is required in production. |
| Headers | A strict Content-Security-Policy (`'self'` only, no inline scripts or styles; Stripe allowed as a form target), Permissions-Policy, HSTS, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, `Cross-Origin-Opener-Policy`. |
| Real client IP | Lockouts and rate limits use the address the last trusted proxy saw (`TRUSTED_PROXY_COUNT`, 1 on Railway); addresses a visitor adds to `X-Forwarded-For` are ignored. |

## Local development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env && set -a && . ./.env && set +a     # DJANGO_DEBUG=1, SQLite, console email
python manage.py migrate
python manage.py createsuperuser
python manage.py setup_admin_2fa you@example.com   # prints a setup key for your authenticator app
python manage.py runserver                          # admin at http://localhost:8000/admin/ in debug
```

Fill the database and preview a digest in the terminal:

```bash
python manage.py ingest_permits --since 2026-11-24 --until 2026-11-25
python manage.py send_digests          # needs a user with an active Subscription; emails print to the console
```

On Postgres, `ingest_permits` fetches 8 sources at once (`--workers N` to change it). Sources on the same website, or for the same jurisdiction, always run one after another, so no site ever sees more than one request stream from us and the polite delays still apply. On SQLite it runs one source at a time.

A source that already ran successfully today for the same dates is skipped, so running the job again (to retry the one source that failed, or after a crash midway) only fetches what's missing. A wider range, such as a 30-day backfill after the daily 3-day run, still fetches. Use `--force` to fetch everything again.

To try payments, use Stripe test keys and forward webhooks with the Stripe CLI:
`stripe listen --forward-to localhost:8000/billing/webhook/` (it prints the `STRIPE_WEBHOOK_SECRET` to use).

### Scrapers on their own

```bash
python -m permits sources
python -m permits fetch atlanta_accela --since 2026-11-01 --until 2026-11-15 -v
python -m permits fetch atlanta_arcgis --all      # ~36k historical rows, ~20 s
```

Output goes to `data/` (ignored by git) as CSV and JSON Lines.

## Checks

```bash
ruff check . && ruff format --check .
pytest
DJANGO_DEBUG=1 python manage.py makemigrations --check --dry-run
```

Tests run offline: the scrapers against synthetic copies of the portals' markup, Stripe through mocks and
webhook payloads signed the way Stripe signs them.

## Deploying to Railway

Two services from this repo, plus Postgres. Their settings (start commands, health check, cron schedule,
domains, regions) live in `.railway/railway.ts` and are applied with `railway config apply`; see
`.railway/README.md`. Variables are set in the dashboard.

1. **Postgres**: add the Postgres plugin. Reference its `DATABASE_URL` in both services below.
2. **Web service** (`yolo-ironman`): runs migrations and the cache table on each start, then gunicorn, with a
   health check on `/healthz`. Set:
   - `DJANGO_SECRET_KEY`: `python -c "import secrets; print(secrets.token_urlsafe(50))"`
   - `ADMIN_URL`: a secret path for the admin, e.g. `python -c "import secrets; print(secrets.token_urlsafe(9))"`
   - `SITE_URL`: `https://<your domain>` (also the default `DJANGO_CSRF_TRUSTED_ORIGINS`)
   - `DJANGO_ALLOWED_HOSTS`: your domain (the Railway domain is added automatically)
   - Pro is off by default (free, sponsor-supported launch). To sell it, set `PRO_ENABLED=1` and
     `STRIPE_PRICE_ID` (one metro), `PRICE_DISPLAY`, optionally `STRIPE_PRICE_ID_ALL` and `PRICE_DISPLAY_ALL`
     (every metro). Sponsorships use Stripe whatever this is: `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`.
   - The Advertise page (self-serve sponsor slots) is off by default until the digest has enough readers: its
     links and the "sponsored" mentions are hidden and `/advertise/` is a 404. Set `ADVERTISE_ENABLED=1` to open
     it. Sponsors added in the admin still run either way.
   - Reddit Ads pixel (optional): `REDDIT_PIXEL_ID` (Reddit Ads → Events Manager → your pixel's ID, `a2_…`).
     Records page visits, sign-ups (`SignUp`) and Pro or sponsor payments (`Purchase`, with the value), and is off
     for visitors who opt out or send Global Privacy Control, like Google's tag.
   - "Continue with Google / Microsoft" (optional; each button appears once both of its values are set):
     `GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET` (Google Cloud console → APIs & Services → Credentials →
     OAuth client ID, type Web application) and `MICROSOFT_OAUTH_CLIENT_ID` / `MICROSOFT_OAUTH_CLIENT_SECRET`
     (Microsoft Entra admin center → App registrations; supported account types: any organizational directory
     and personal Microsoft accounts; add a client secret). Redirect URIs:
     `https://<your domain>/accounts/google/login/callback/` and `https://<your domain>/accounts/microsoft/login/callback/`.
   - Sponsor images (optional): add a bucket (Railway: New → Bucket; or Cloudflare R2 / S3) and give the web
     service its credentials. With a Railway bucket, paste into the `yolo-ironman` service's Variables → Raw Editor
     (replace `tidy-tin` with the bucket's name):
     `AWS_STORAGE_BUCKET_NAME=${{tidy-tin.BUCKET}}`, `AWS_S3_ENDPOINT_URL=${{tidy-tin.ENDPOINT}}`,
     `AWS_S3_REGION_NAME=${{tidy-tin.REGION}}`, `AWS_ACCESS_KEY_ID=${{tidy-tin.ACCESS_KEY_ID}}`,
     `AWS_SECRET_ACCESS_KEY=${{tidy-tin.SECRET_ACCESS_KEY}}` (Railway's own names `BUCKET`, `ENDPOINT`, … also
     work). If the bucket's Credentials tab says path-style URLs, add `AWS_S3_ADDRESSING_STYLE=path`. Then run
     `python manage.py check_bucket` in the service's console. The bucket stays private: the site serves the
     images. Without a bucket, the upload field is hidden.
   - `SENTRY_DSN` (optional): errors go to sentry.io, without personal data; set it on the cron service too,
     where it also reports each failing scraper and alerts if the daily run fails or doesn't run
     (Sentry Crons monitor `daily-ingest`). `SENTRY_TRACES_SAMPLE_RATE` (default 0) turns on performance traces.
   - `ADMIN_EMAILS` (optional, cron service): comma-separated addresses emailed when `check_sources` finds a
     source that's failing, has gone quiet for longer than usual, or whose new permits dropped sharply. It runs
     after every daily ingest and also raises a Sentry warning per problem source. The same check is in the
     admin under Ingest runs → **Source health**.
   - `MAILING_ADDRESS`: your postal address, printed in every digest's footer (required for commercial email)
   - Legal pages (`/terms/`, `/privacy/`): `LEGAL_NAME` (the business that runs the site, e.g. `Acme LLC`;
     defaults to the site name), `LEGAL_STATE` (whose law governs the terms, e.g. `Georgia`; the governing-law
     section is left out until it's set) and `PRIVACY_CONTACT_EMAIL`
   - `SPONSOR_REVIEW_EMAIL` (who reviews new sponsorships); optionally `SPONSOR_WEEKLY_PRICE_CENTS`,
     `SPONSOR_MAX_PER_SLOT`, `SPONSOR_MAX_WEEKS` and the `FREE_*` limits
   - Email: `RESEND_API_KEY` (resend.com → API Keys; sends over HTTPS) and `DEFAULT_FROM_EMAIL`, e.g.
     `New Pulls <digest@newpulls.com>` on a domain verified in Resend. Railway's Free, Trial and Hobby plans
     block SMTP, so use the API key there; on Pro, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER` and
     `EMAIL_HOST_PASSWORD` (SMTP) also work. Set the same on the cron service, which sends the digests.
     Sends give up after `EMAIL_TIMEOUT` seconds (default 10).
3. **Cron service** (`cron_job_scraper`): the same repo and the same variables (at least `DATABASE_URL`,
   `DJANGO_SECRET_KEY`, `ADMIN_URL`, `SITE_URL` and the email settings; Railway's shared variables make this
   easy). Daily at 11:00 UTC (6 AM EST / 7 AM EDT) it runs `ingest_permits`, `check_sources`, then
   `send_digests`; digests still go out if a scraper fails, and the run is marked failed. A source's first
   successful run fetches the last 30 days, so a new database fills itself on the first run.
4. **Stripe**:
   - Create a Product with a recurring Price; its ID is `STRIPE_PRICE_ID`.
   - Add a webhook endpoint `https://<your domain>/billing/webhook/` for `checkout.session.completed`,
     `checkout.session.async_payment_succeeded` (sponsorships) and `customer.subscription.created`, `.updated`, `.deleted`, `.paused`, `.resumed`; its signing secret is
     `STRIPE_WEBHOOK_SECRET`.
   - Turn on the Customer portal (Settings → Billing → Customer portal) so subscribers can cancel and update cards.
5. **First admin**: from the web service's shell (`railway ssh` or `railway run`), run
   `python manage.py createsuperuser` and then `python manage.py setup_admin_2fa <email>`; add the setup key
   to an authenticator app and keep the backup codes somewhere safe.
6. **Email**: any SMTP provider. Set up SPF/DKIM for the `DEFAULT_FROM_EMAIL` domain. Digests carry
   `List-Unsubscribe` one-click headers.

## How the Accela scraper works

Accela Citizen Access is an ASP.NET WebForms site. A search posts the search form back with `__EVENTTARGET` set
to the search button; results come back 10 to a page, and each next page is a postback to the grid's
"Next >" link with the current page's view state. Postbacks must send `Referer` and `Origin` or ACA rejects
them as cross-site request forgery.

All scrapers share `permits/http.py`'s `PoliteSession`: it identifies itself as `NewPullsBot` with a link to
the site's `/bot/` page, obeys each host's robots.txt (Disallow and Crawl-delay), waits at least 1 s between
requests (Accela: 2 s), makes one request at a time, and retries busy servers with backoff and `Retry-After`.
Accela detail pages are read once per permit, not on every daily look-back.

- **Atlanta** has Start/End date fields, so the scraper runs one search per day (~140 records, ~30 s a day).
  Paging continues past the "100+" in the grid header.
- **Gwinnett** has no date fields; the scraper searches each commercial permit type listed in
  `permits/sources.py` and pages back until a whole page is older than the start date.
- The grid's "Download results" export didn't return a file outside a browser, so the scraper reads the grid.

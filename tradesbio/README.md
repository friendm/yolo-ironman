# TradesBio

A simple link page for tradespeople: `tradesbio.com/<name>` with Call, Text and Save contact buttons, a short
bio, license number, a list of links, and a QR code to print. Owners sign in with an emailed one-time link (no
passwords) and see page views and clicks per link.

It's a separate Django project from New Pulls and deploys as its own Railway service (`tradesbio`, defined in
`.railway/railway.ts`, building only this folder). It shares New Pulls' Postgres server, with its tables in their
own schema (`DB_SCHEMA`, default `tradesbio`).

## Run locally

```
cd tradesbio
pip install -r requirements.txt
DJANGO_DEBUG=1 python manage.py migrate
DJANGO_DEBUG=1 python manage.py runserver
```

Sign-in emails print to the console unless `RESEND_API_KEY` is set. To check email on Railway, run
`python manage.py send_test_email you@example.com`: it sends one straight away and shows the settings and any error. Tests: `cd tradesbio && pytest -q`.

## Railway variables (service `tradesbio`)

| Variable | Value |
|---|---|
| `DJANGO_SECRET_KEY` | a new random value, not New Pulls' |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` |
| `DJANGO_ALLOWED_HOSTS` | `tradesbio.com,www.tradesbio.com` |
| `SITE_URL` | `https://tradesbio.com` |
| `RESEND_API_KEY` | a Resend key that can send from the from-address domain |
| `DEFAULT_FROM_EMAIL` | `TradesBio <hello@mail.tradesbio.com>` (the domain must be verified in Resend) |
| `ADMIN_URL` | optional secret admin path, e.g. `manage-<random>`; no admin without it |
| `SENTRY_DSN` | optional |
| `DOMAIN_AFFILIATE_URL` | optional, your domain affiliate link (e.g. GoDaddy via CJ Affiliate). Shows a "Want your own web address?" card in the editor after setup, with an affiliate disclosure |
| `DOMAIN_AFFILIATE_NAME` | optional, the company that link goes to; default `GoDaddy` |
| `NEWPULLS_URL` | optional, default `https://newpulls.com`; empty hides the "Get leads today" card |
| `LEGAL_NAME` | optional, the business that runs TradesBio (e.g. `Acme LLC`), shown in the terms and footer |
| `LEGAL_STATE` | optional, the state whose law governs the terms; the governing-law section is hidden until set |
| `CONTACT_EMAIL` | optional, for privacy requests and "Report this page" links |
| `GOOGLE_ANALYTICS_ID` | optional, TradesBio's own GA4 ID (`G-...`), not New Pulls'. Loads on TradesBio's own pages only |

### Logos and license photos

Tradespeople can upload a logo (shown instead of their initials and in the saved contact) and a photo of
their license. Both need a bucket (Railway's disk is wiped on every deploy); without one the upload box is hidden. The New Pulls bucket can be shared: TradesBio's files go in its
own `tradesbio/` folder. Add these variable references to the `tradesbio` service (use your bucket's name):

```
AWS_STORAGE_BUCKET_NAME=${{tidy-tin.BUCKET}}
AWS_S3_ENDPOINT_URL=${{tidy-tin.ENDPOINT}}
AWS_S3_REGION_NAME=${{tidy-tin.REGION}}
AWS_ACCESS_KEY_ID=${{tidy-tin.ACCESS_KEY_ID}}
AWS_SECRET_ACCESS_KEY=${{tidy-tin.SECRET_ACCESS_KEY}}
```

Then check it in the service's console with `python manage.py check_bucket`. Every photo is re-encoded (only
real JPEG, PNG or WebP get through, camera and GPS data are dropped) and served by the site, so the bucket stays
private.

## Safety

- Links must be `http(s)` addresses; others (`javascript:`, `data:`) are refused. Visitors reach them through
  `/go/<id>`, which counts the click and only redirects to addresses saved on a public page.
- Strict Content-Security-Policy (no inline scripts or styles), CSRF on every form, one-time sign-in links that
  need a button press (so email scanners can't use them up), and rate limits on sign-in emails.
- Admins can hide abusive pages (Pages → "Hide selected pages").

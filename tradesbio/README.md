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

Sign-in emails print to the console unless `RESEND_API_KEY` is set. Tests: `cd tradesbio && pytest -q`.

## Railway variables (service `tradesbio`)

| Variable | Value |
|---|---|
| `DJANGO_SECRET_KEY` | a new random value, not New Pulls' |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` |
| `DJANGO_ALLOWED_HOSTS` | `tradesbio.com,www.tradesbio.com` |
| `SITE_URL` | `https://tradesbio.com` |
| `RESEND_API_KEY` | a Resend key that can send from the from-address domain |
| `DEFAULT_FROM_EMAIL` | `TradesBio <hello@tradesbio.com>` (the domain must be verified in Resend) |
| `ADMIN_URL` | optional secret admin path, e.g. `manage-<random>`; no admin without it |
| `SENTRY_DSN` | optional |

## Safety

- Links must be `http(s)` addresses; others (`javascript:`, `data:`) are refused. Visitors reach them through
  `/go/<id>`, which counts the click and only redirects to addresses saved on a public page.
- Strict Content-Security-Policy (no inline scripts or styles), CSRF on every form, one-time sign-in links that
  need a button press (so email scanners can't use them up), and rate limits on sign-in emails.
- Admins can hide abusive pages (Pages → "Hide selected pages").

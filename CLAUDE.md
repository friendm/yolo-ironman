# Working on New Pulls

## Shipping changes

- **Always open a pull request and merge it** when a change is finished and its tests pass: the owner wants
  every change shipped without being asked. Open the PR against `master`, wait for the `test` check to pass,
  then merge (merge commit). Don't merge with a failing check: fix it first.
- Run `ruff format .`, `ruff check .` and `pytest -q` before committing.
- Say in the final message what was merged, with the PR link, and anything the owner must still do by hand
  (Railway variables, DNS, third-party dashboards).

## Owner to-do list

- `docs/OWNER_TODO.md` lists what only the owner can do (Railway variables, Stripe, Reddit, affiliates, legal).
  Read it when the owner asks what's left. Add every new manual step to it in the same PR as the change that
  needs it, and tick items off when the owner says they're done.

## Ground rules

- Scrape politely: obey robots.txt (`permits/http.py` PoliteSession), never get around a block or CAPTCHA.
- Privacy: never show owner names; no house numbers or contractor phone numbers on public pages.
- Secrets live in Railway variables only, never in the repo or in chat.
- Production runs on Railway (project `innovative-energy`): web service `yolo-ironman`, daily job
  `cron_job_scraper`, Postgres. Service settings are in `.railway/railway.ts` (applied with
  `railway config apply`, not on deploy).

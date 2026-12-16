// Railway Infrastructure as Code for New Pulls: the web service and the daily cron service.
// Railway doesn't read this on deploy. Apply it from your computer with the Railway CLI:
//   cd .railway && npm install && cd ..
//   railway link            # the New Pulls project, production environment
//   railway config plan     # read it: it should only change/create "web" and "cron"
//   railway config apply
// See .railway/README.md.
import { defineRailway, github, project, service } from "railway/iac";

// A named partial: this file only ever touches the services it declares. Postgres, and anything else in the
// project, is left alone (never deleted), even though it isn't listed here.
export const partial = "newpulls";

// Must match the names on your Railway canvas exactly, or `plan` will offer to *create* a new service.
const WEB = "web";
const CRON = "cron";
const REPO = "friendm/yolo-ironman";
const BRANCH = "master";

export default defineRailway(() => {
  const web = service(WEB, {
    source: github(REPO, { branch: BRANCH }),
    build: { builder: "RAILPACK" },
    // Migrations run before gunicorn on every deploy, so the database is always up to date.
    start:
      "sh -c 'python manage.py migrate --noinput && python manage.py createcachetable && " +
      "python manage.py collectstatic --noinput && exec gunicorn config.wsgi --workers 2 --access-logfile -'",
    healthcheck: "/healthz",
    healthcheckTimeout: 300,
    deploy: { restartPolicyType: "ON_FAILURE", restartPolicyMaxRetries: 10 },
    domains: ["newpulls.com", "www.newpulls.com"],
  });

  // Runs once a day at 11:00 UTC (6 AM EST / 7 AM EDT), then stops. A source that has never run backfills
  // 30 days on its first run, so the first run on a new database takes a few hours.
  const cron = service(CRON, {
    source: github(REPO, { branch: BRANCH }),
    build: { builder: "RAILPACK" },
    start:
      "sh -c 'python manage.py ingest_permits; status=$?; python manage.py check_sources; " +
      "python manage.py send_digests && exit $status'",
    deploy: { cronSchedule: "0 11 * * *", restartPolicyType: "NEVER" },
  });

  return project("New Pulls", {
    // Variables stay in the Railway dashboard: this file never reads, changes or deletes them.
    // Copy the web service's variables to the cron service once (Variables → Raw Editor).
    variables: { managed: false },
    resources: [web, cron],
  });
});

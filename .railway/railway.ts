// Railway Infrastructure as Code for New Pulls (Railway project "innovative-energy").
// Railway doesn't read this on deploy. Apply it from your computer with the Railway CLI, from the repo root:
//   cd .railway && npm install && cd ..
//   railway link            # innovative-energy, production
//   railway config plan     # read it: no "delete"/"destroy" lines
//   railway config apply
// See .railway/README.md.
//
// This file describes the WHOLE project (it started from `railway config pull`), so every resource on the
// canvas must stay listed here: anything left out would be planned for deletion.
import { bucket, defineRailway, github, postgres, project, service } from "railway/iac";

const START_WEB =
  "sh -c 'python manage.py migrate --noinput && python manage.py createcachetable && " +
  "python manage.py collectstatic --noinput && exec gunicorn config.wsgi --workers 2 --access-logfile -'";

// Scrapers, then the source health check, then the digests. Digests still go out if a scraper failed; the
// run's exit status still reports the failure.
const START_CRON =
  "sh -c 'python manage.py ingest_permits; status=$?; python manage.py check_sources; " +
  "python manage.py send_digests && exit $status'";

// TradesBio (tradesbio/ in this repo): its own Django app on its own domain. It uses the same Postgres server
// with its tables in a separate "tradesbio" schema, which ensure_schema creates before migrating.
const START_TRADESBIO =
  "sh -c 'python manage.py ensure_schema && python manage.py migrate --noinput && " +
  "python manage.py createcachetable && python manage.py collectstatic --noinput && " +
  "exec gunicorn tb.wsgi --workers 2'";

export default defineRailway(() => {
  const repo = github("friendm/yolo-ironman", { branch: "master", checkSuites: false });

  // Unchanged from the pulled configuration.
  const Postgres = postgres("Postgres", {
    region: "us-west2",
    volume: {
      alerts: { usage: { "100": {}, "80": {}, "95": {} } },
      allowOnlineResize: true,
      region: "us-west2",
      sizeMB: 5000,
    },
  });
  Postgres.deploy = { multiRegionConfig: { "us-west2": { numReplicas: 1 } } };
  Postgres.networking = { privateNetworkEndpoint: "postgres" };

  // Unchanged: the storage bucket.
  const tidyTin = bucket("tidy-tin", { region: "iad" });

  // The website.
  const web = service("yolo-ironman", {
    source: repo,
    build: { buildEnvironment: "V3", builder: "RAILPACK" },
    replicas: { "us-west2": 1 },
    // Migrations run before gunicorn on every deploy, so the database is always up to date.
    start: START_WEB,
    healthcheck: "/healthz",
    healthcheckTimeout: 300,
    deploy: { restartPolicyType: "ON_FAILURE", restartPolicyMaxRetries: 10 },
    // www needs a CNAME at your DNS provider; Railway shows the target after apply.
    domains: ["newpulls.com", "www.newpulls.com"],
  });

  // The daily job: runs at 11:00 UTC (6 AM EST / 7 AM EDT), then stops.
  // Moved from us-east4 to us-west2, next to Postgres: the ingest makes many small database queries, and
  // each one crossing the country adds ~60 ms.
  const cron = service("cron_job_scraper", {
    source: repo,
    build: { buildEnvironment: "V3", builder: "RAILPACK" },
    replicas: { "us-west2": 1 },
    start: START_CRON,
    deploy: { cronSchedule: "0 11 * * *", restartPolicyType: "NEVER" },
  });

  // TradesBio: builds only the tradesbio/ folder and redeploys only when it changes.
  const tradesbio = service("tradesbio", {
    source: github("friendm/yolo-ironman", { branch: "master", checkSuites: false, rootDirectory: "tradesbio" }),
    build: { buildEnvironment: "V3", builder: "RAILPACK", watchPatterns: ["tradesbio/**"] },
    replicas: { "us-west2": 1 },
    start: START_TRADESBIO,
    healthcheck: "/healthz",
    healthcheckTimeout: 300,
    deploy: { restartPolicyType: "ON_FAILURE", restartPolicyMaxRetries: 10 },
    // Added in the dashboard (this file can't create custom domains); listed so a later apply keeps them.
    // Both need DNS records at your DNS provider, shown in tradesbio > Settings > Networking.
    domains: ["tradesbio.com", "www.tradesbio.com"],
  });

  return project("innovative-energy", {
    // Variables stay in the Railway dashboard: this file never reads, changes or deletes them.
    variables: { managed: false },
    resources: [Postgres, web, cron, tidyTin, tradesbio],
  });
});

# Owner to-do list

Things only the owner can do: dashboards, Railway variables, sign-ups and checks. Claude keeps this list up
to date. When something is done, tick it (`[x]`) or tell Claude and it will. Newest additions are marked with
the date they were added.

Railway: project `innovative-energy`. New Pulls = web service `yolo-ironman` + cron service `cron_job_scraper`
(most variables go on **both**). TradesBio = its own service. Variables: service → Variables → New Variable
(or Raw Editor to paste several). Never paste secret values into chat.

## Do now (free launch)

- [ ] **New Pulls mailing address** (required by law in marketing email; the site warns until it's set):
      `MAILING_ADDRESS` on `yolo-ironman` and `cron_job_scraper`, e.g. `123 Main St, Suite 4, Atlanta, GA 30303`.
      A PO box or virtual mailbox is fine.
- [ ] **Legal details, New Pulls** (`yolo-ironman`): `LEGAL_NAME` (e.g. `Acme LLC`), `LEGAL_STATE`
      (e.g. `Georgia`), `PRIVACY_CONTACT_EMAIL`.
- [ ] **Legal details, TradesBio**: `LEGAL_NAME`, `LEGAL_STATE`, `CONTACT_EMAIL` (also turns on the
      "Report this page" link on public pages).
- [ ] **Have a lawyer review** both sites' Terms and Privacy pages (`/terms/`, `/privacy/` on New Pulls;
      `/terms`, `/about#privacy` on TradesBio), especially the liability cap, governing state and the Premium
      auto-renewal wording. Commitments the pages make that you must keep:
  - answer privacy/data requests within 30 days
  - email users about significant changes to the terms
  - (once Premium is on) 30 days' notice before a price change
  - (once advertising is on) refund sponsors whose ad is refused before it runs
  - email Premium "coming soon" sign-ups when Premium opens (the pricing card promises it)
- [ ] **TradesBio email test**: in the TradesBio service's console, run
      `python manage.py send_test_email you@example.com` and check it arrives (not in spam).
- [ ] **Bucket checks**: run `python manage.py check_bucket` in the console of `yolo-ironman` and of TradesBio.

## Google Tag Manager

- [ ] **Publish the container** (added 2026-12-21): in Tag Manager, open `GTM-TFMHNJX8`, add your tags and press
      Submit. Use Preview on newpulls.com and tradesbio.com to check they fire. If a site has `GOOGLE_ANALYTICS_ID`
      set in Railway, don't also add that same Analytics ID in Tag Manager, or visits count twice.

## Reddit ads

- [ ] **Point ads at the landing page**: in Reddit Ads, change each ad's destination URL to the `/reddit/`
      links in `outward-advertising/reddit/copy.md` (e.g. `https://newpulls.com/reddit/?utm_source=reddit…`).
- [ ] **Reddit pixel**: Reddit Ads → Events Manager → create/open your pixel → copy its ID (`a2_…`).
      Set `REDDIT_PIXEL_ID` on `yolo-ironman`. After the deploy, open newpulls.com with the Reddit Pixel Helper
      Chrome extension and check it sees `PageVisit`; sign up with a test email to see `SignUp`.
- [ ] In Events Manager, use `SignUp` as the conversion event for your campaigns.

## Money from TradesBio (no fees)

- [ ] **GoDaddy affiliate** (added 2026-12-18): apply through CJ Affiliate (cj.com → publisher sign-up →
      find GoDaddy → apply). Once approved, copy your GoDaddy link and set `DOMAIN_AFFILIATE_URL` on the
      TradesBio service. The "Want your own web address?" card then appears in owners' editors.
      (Another registrar instead? Also set `DOMAIN_AFFILIATE_NAME`, e.g. `Namecheap`.)

## Turning on Premium (when ready to charge)

1. [ ] **Stripe account**: sign up at stripe.com, finish activation (business details, bank account for
       payouts, tax settings). Do steps 2–4 in **Test mode** first, then again in Live mode.
2. [ ] **Product and prices**: Product catalog → Add product → name it **Premium** (this name shows on checkout
       and receipts) → recurring monthly price, e.g. $49. Copy the price ID (`price_…`).
       Optional: a second recurring price for "every metro"; copy its ID too.
3. [ ] **Webhook**: Developers → Webhooks → Add endpoint `https://newpulls.com/billing/webhook/` with events
       `checkout.session.completed`, `checkout.session.async_payment_succeeded`,
       `customer.subscription.created`, `.updated`, `.deleted`, `.paused`, `.resumed`. Copy the signing secret
       (`whsec_…`).
4. [ ] **Customer portal**: Settings → Billing → Customer portal → turn on (lets subscribers cancel and change
       cards; the terms promise this).
5. [ ] **Railway variables** on `yolo-ironman` (the cron service also needs `PRICE_DISPLAY`, used in the digests):
       `STRIPE_SECRET_KEY` (Developers → API keys, `sk_live_…`), `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_ID`,
       `PRICE_DISPLAY` (e.g. `$49/month`), optionally `STRIPE_PRICE_ID_ALL` and `PRICE_DISPLAY_ALL`.
6. [ ] **Switch it on**: `PRO_ENABLED=1` on both services. (The code calls it "Pro"; customers see "Premium".)
7. [ ] **Test**: subscribe with your own card, check the account shows Premium, set the digest to Daily in
       preferences and check the next one has phone numbers, then cancel in the portal and check it stays on to the end of the month.
8. [ ] **Tell the waiting list**: email free subscribers that Premium is open (the site promised to).
9. [ ] Google Ads (only if you use it): the purchase conversion is named `Pro subscription`; if you name it
       differently in Google Ads, set `GOOGLE_ADS_PRO_CONVERSION_NAME` to match.

## Later

- [ ] **Open advertising** once the digest has enough readers: `ADVERTISE_ENABLED=1` on `yolo-ironman`,
      `SPONSOR_REVIEW_EMAIL` (who approves sponsors). Needs Stripe (steps 1, 3 and 5 above).
- [ ] **Optional monitoring**: `SENTRY_DSN` on both New Pulls services and TradesBio; `ADMIN_EMAILS` on
      `cron_job_scraper` for scraper-health alerts.
- [ ] **Optional sign-in buttons**: Google and Microsoft OAuth (see README → Web service).

## Done

- [x] TradesBio sign-in email: `RESEND_API_KEY` and `DEFAULT_FROM_EMAIL` set (2026-12)
- [x] New Pulls bucket variables (`AWS_*=${{tidy-tin.*}}`) set (2026-12)

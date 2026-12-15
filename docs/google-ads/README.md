# Google Ads: Atlanta launch

Everything here is ready to use except the parts that need your Google account (steps 1, 2 and 5).

## 1. Create the account

1. Go to ads.google.com, create an account, and choose **Switch to Expert Mode** when it offers a
   guided campaign (otherwise it creates a Performance Max campaign you don't want).
2. Create the account **without** a campaign, then add billing.
3. In **Admin > Account settings**, turn on **auto-tagging** (it adds `gclid` to ad clicks; the site
   saves it on new accounts).

## 2. Create the conversion actions

In **Goals > Conversions > New conversion action > Website**, set up these three with *Use Google tag*,
and copy each one's **conversion label** (the part after the slash in `send_to: 'AW-123456789/AbC...'`):

| Conversion action | Category | Value | Count | Environment variable |
| --- | --- | --- | --- | --- |
| Free signup | Sign-up | No value | One | `GOOGLE_ADS_SIGNUP_LABEL` |
| Pro subscription | Purchase | Use different values (the site sends $49) | One | `GOOGLE_ADS_PRO_LABEL` |
| Sponsorship | Purchase | Use different values (the site sends the order amount) | Every | `GOOGLE_ADS_SPONSOR_LABEL` |

Make **Free signup** the primary goal for bidding at first; Pro and Sponsorship can be secondary until
there are enough of them.

Also create one **Import > Other data sources > Track conversions from clicks** action named exactly
**Pro subscription (offline)** if you want to upload upgrades that happen weeks after the click (step 6),
and set `GOOGLE_ADS_PRO_CONVERSION_NAME` to that name.

## 3. Turn tracking on (Railway, web service)

```
GOOGLE_ADS_ID=AW-123456789
GOOGLE_ADS_SIGNUP_LABEL=...
GOOGLE_ADS_PRO_LABEL=...
GOOGLE_ADS_SPONSOR_LABEL=...
PRIVACY_CONTACT_EMAIL=privacy@yourdomain.com
```

With `GOOGLE_ADS_ID` set, every page loads `static/js/ads.js`, which loads Google's tag, and the
Content-Security-Policy allows Google's ad hosts. Without it, no Google code loads at all.
Visitors who use **Do Not Sell or Share My Info** (footer) or whose browser sends Global Privacy Control
never load the tag.

Conversions fire on: the "You're in" page after a free signup's first confirmation; the Stripe success
page for Pro (deduplicated by the Stripe session ID); the sponsorship thank-you page once paid.

Check it: open the site with **Google Tag Assistant** (tagassistant.google.com), sign up for the free
digest with a test address, and confirm the conversion shows up.

## 4. The campaign

| Setting | Value |
| --- | --- |
| Type | Search. Uncheck **Display Network** and **Search partners**. |
| Locations | Fulton, DeKalb, Gwinnett, Cobb, Clayton, Cherokee, Forsyth, Henry counties (GA). Location options: **Presence: people in or regularly in** |
| Language | English |
| Budget | $25-40/day for the first 3-4 weeks |
| Bidding | **Maximize clicks** with a max CPC around $4; switch to **Maximize conversions** after ~30 free signups |
| Ad schedule | Weekdays 6 AM - 7 PM to start (business buyers) |
| Final URL suffix | `utm_source=google&utm_medium=cpc&utm_campaign=atl-permit-leads` |

### Why the negative keywords matter

Most people searching "building permit atlanta" are homeowners trying to *get* a permit, not businesses
buying leads. The campaign bids only on lead-buyer phrases, and `negative-keywords.csv` blocks the
homeowner and job-seeker searches (how to, apply, cost, fee, status, inspection, jobs ...). After a week,
check **Insights > Search terms** and add any new junk as negatives.

### Ad groups

| Ad group | Lands on | Keywords |
| --- | --- | --- |
| Construction leads | `/free/` (Atlanta preselected) | construction leads atlanta, contractor leads atlanta, subcontractor leads ... |
| New construction | `/permits/ga/city-of-atlanta/new-homes/` | new home construction leads, builder leads atlanta ... |
| Permit data | `/permits/ga/city-of-atlanta/` | building permit data atlanta, building permit list atlanta ... |
| Job-site services | `/free/` (Atlanta, job-site preselected) | dumpster rental leads, roll off dumpster leads ... |
| Commercial build-outs | `/permits/ga/city-of-atlanta/commercial-buildouts/` | tenant improvement leads, commercial remodel leads ... |

All keywords are phrase match. Each ad group has one responsive search ad with 8-10 headlines and 3-4
descriptions (all within Google's 30/90-character limits; `generate.py` checks).

## 5. Import the campaign with Google Ads Editor

1. Install Google Ads Editor, sign in, and download your account.
2. Create the campaign by hand with the settings above (name it exactly
   **Atlanta - Permit leads - Search**).
3. The CSVs point at `https://newpulls.com`. If the site lives elsewhere, change `D` in `generate.py`
   and regenerate.
4. **Account > Import > From file**, or **Keywords and targeting > Make multiple changes** (paste):
   `keywords.csv`, then `negative-keywords.csv`, then `ads.csv`. Editor shows a preview and maps the
   columns; check that the ad groups are created and nothing is flagged.
5. Review, then **Post**.

To change the copy, edit `generate.py` and run `python docs/google-ads/generate.py docs/google-ads`.

## 6. Upload late Pro conversions (optional, weekly)

People often sign up free after an ad click and upgrade weeks later. The site keeps the original click ID
on the account, so those upgrades can be credited to the ad:

```
python manage.py export_ad_conversions --days 30 -o pro-conversions.csv
```

Upload it in **Goals > Conversions > Uploads**. Google ignores rows it has already received and clicks
older than 90 days.

## 7. What to watch in week one

- **Search terms**: add negatives for anything homeowner-ish.
- **Cost per free signup**: the number to beat is what a signup is worth to you (sponsor revenue per
  subscriber plus Pro upgrades).
- **Landing pages**: if the permit-page ad groups convert worse than `/free/`, point them at `/free/`.

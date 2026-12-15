# Outward advertising

Ad copy and images for the free, sponsor-supported launch (Atlanta metro first). Every claim matches what the
site does today: free weekly digest every Monday, no card, address + job value + contractor name, 17 lead types,
Atlanta / Gwinnett / DeKalb / Alpharetta / Johns Creek. Sample permits in the images use made-up street-only
addresses and company names.

| Folder | What's in it |
| --- | --- |
| `google/copy.md` | Responsive search ads for 4 ad groups (15 headlines, 4 descriptions each), keywords, negatives, sitelinks, callouts |
| `google/responsive-search-ads.csv` | The same ads, ready to import with Google Ads Editor |
| `google/images/` | Display / Performance Max images: 1200×628, 1200×1200, 960×1200 for 5 concepts, plus square and wide logos |
| `reddit/copy.md` | Headlines, call to action, destination URL and subreddits for 5 Reddit ads |
| `reddit/images/` | 1080×1080, 1080×1350 and 1200×628 for the same 5 concepts |
| `source/` | `ad_copy.py` (the copy; checks character limits and writes the files above), `ad.html` + `render.js` (the images) |

Concepts: **general** (your next customer just pulled a permit), **dumpster** (roll-off and job-site services),
**roofing**, **suppliers** (suppliers and subs), **atlanta** (local, lists the areas).

## Landing pages and tracking

Every ad goes to the free sign-up (`/free/`) with the area and lead types already picked, so the click is one
email address away from a sign-up, and with `utm_source` / `utm_medium` / `utm_campaign` tags. The site saves those
tags (and Google's `gclid`) with each new account, so you can count sign-ups per ad in the admin. For Google's own
conversion tracking, follow `docs/google-ads/README.md` (set `GOOGLE_ADS_ID` and the free sign-up label).
Reddit's pixel isn't installed; the UTM tags cover it.

## Changing things

```sh
cd outward-advertising/source
python ad_copy.py      # edit the lists first; fails if a line is over a platform's limit
node render.js         # re-renders every image (needs Playwright + Chromium)
```

## Launch notes

- Target the Atlanta metro by location; send each ad group to its own landing URL (already set).
- Start small (e.g. $10–20/day per platform) and keep the concept that brings sign-ups cheapest.
- Reddit: leave comments on and answer them. Communities notice ads, and a straight answer ("it's free, we read
  public permit records, one email on Mondays") does better than silence.

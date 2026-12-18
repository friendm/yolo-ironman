"""All ad copy in one place. `python ad_copy.py` checks every line against the platforms' character limits and
writes google/copy.md, google/responsive-search-ads.csv (Google Ads Editor) and reddit/copy.md."""

import csv
from pathlib import Path
from urllib.parse import urlencode

SITE = "https://newpulls.com"
OUT = Path(__file__).resolve().parent.parent
ATL = "City of Atlanta, GA"
GWINNETT = "Gwinnett County (unincorporated), GA"


def landing(source: str, campaign: str, area: str | None = None, targets=()) -> str:
    """The landing page or free sign-up form, pre-filled with the area and lead types the ad is about, plus UTM tags
    (the site saves these with the account; Google's gclid is added by auto-tagging)."""
    q = [("area", area)] if area else []
    q += [("target", t) for t in targets]
    q += [
        ("utm_source", source),
        ("utm_medium", "paid_social" if source == "reddit" else "cpc"),
        ("utm_campaign", campaign),
    ]
    # Reddit clicks land on a page that explains the digest first (marketing/reddit.html); search ads go
    # straight to the form, since the searcher already knows what they want.
    page = "reddit/" if source == "reddit" else "free/"
    return f"{SITE}/{page}?{urlencode(q)}"


# Google responsive search ads: up to 15 headlines (30 chars) and 4 descriptions (90 chars) per ad,
# two 15-char display path fields. Keywords are phrase/exact match; add the negatives to the campaign.
GOOGLE = [
    {
        "group": "Building permit leads (Atlanta)",
        "url": landing("google", "permits-atlanta", ATL),
        "path": ("permits", "atlanta"),
        "headlines": [
            "Atlanta Building Permit Leads",
            "New Permits Every Monday",
            "Free Weekly Permit Digest",
            "No Card Needed",
            "Sorted Into Lead Types",
            "See Who Pulled the Permit",
            "Job Value on Every Lead",
            "Atlanta, Gwinnett, DeKalb",
            "Contractor Name Attached",
            "Leads From Public Permits",
            "Get Permit Leads Free",
            "17 Kinds of Leads",
            "Find Jobs Before Others Call",
            "One Email, Your Area",
            "New Pulls: Permit Leads",
        ],
        "descriptions": [
            "New building permits in your area, sorted by the work you sell. Free every Monday.",
            "Address, job value and the contractor on every lead. No card, no trial. Takes a minute.",
            "Atlanta, Gwinnett, DeKalb, Alpharetta and Johns Creek. Pick your area and lead types.",
            "We read city and county permit records so you don't have to. Unsubscribe any time.",
        ],
        "keywords": [
            "building permit leads",
            "construction leads atlanta",
            "new construction leads",
            "building permits atlanta",
            "gwinnett building permits",
            "permit data",
            "contractor leads",
        ],
    },
    {
        "group": "Dumpster and roll-off",
        "url": landing("google", "dumpster-atlanta", GWINNETT, ["job_site", "demolition"]),
        "path": ("dumpster", "leads"),
        "headlines": [
            "Dumpster Rental Leads",
            "Roll-Off Leads, Free Weekly",
            "Demo Permits Near Your Yard",
            "New Remodel and Demo Jobs",
            "Know Who Needs a Dumpster",
            "Leads Before Anyone Calls",
            "Free Weekly Permit Digest",
            "No Card Needed",
            "Contractor Name Attached",
            "Atlanta-Area Permits",
            "Job Value on Every Lead",
            "New Home Starts Near You",
            "Get Roll-Off Leads Free",
            "Builders Who Need Bins",
            "New Pulls: Permit Leads",
        ],
        "descriptions": [
            "Demolition, remodel and new-home permits near your yard, with the contractor's name.",
            "Call builders the week their permit is issued, before the job-site orders go out.",
            "Free every Monday. No card. Pick your county and the kinds of jobs you serve.",
            "Atlanta, Gwinnett, DeKalb, Alpharetta and Johns Creek permits, in one short email.",
        ],
        "keywords": [
            "dumpster rental leads",
            "roll off dumpster leads",
            "roll off marketing",
            "dumpster business leads",
            "demolition permits",
            "construction dumpster customers",
        ],
    },
    {
        "group": "Roofing",
        "url": landing("google", "roofing-atlanta", GWINNETT, ["roofing"]),
        "path": ("roofing", "leads"),
        "headlines": [
            "Roofing Permit Leads",
            "Every New Reroof Permit",
            "Roofing Leads, Free Weekly",
            "See Who's Roofing What",
            "Reroof Permits in Your County",
            "New Home Roofs Near You",
            "Free Weekly Permit Digest",
            "No Card Needed",
            "Job Value on Every Lead",
            "Atlanta-Area Permits",
            "Contractor Name Attached",
            "Get Roofing Leads Free",
            "Supply Leads for Roofers",
            "Track Roofing Competitors",
            "New Pulls: Permit Leads",
        ],
        "descriptions": [
            "Every new reroof and new-home permit in your county, with job value and contractor.",
            "Roofing suppliers, gutter and solar companies: see the jobs the week they're permitted.",
            "Free every Monday. No card. Pick your county and your lead types in a minute.",
            "Atlanta, Gwinnett, DeKalb, Alpharetta and Johns Creek permits, in one short email.",
        ],
        "keywords": [
            "roofing leads",
            "roofing permit leads",
            "reroof permits",
            "roofing supply leads",
            "roofing permits atlanta",
        ],
    },
    {
        "group": "Suppliers and subs",
        "url": landing("google", "suppliers-atlanta", ATL, ["new_homes", "commercial_buildouts"]),
        "path": ("suppliers", "leads"),
        "headlines": [
            "Leads for Suppliers and Subs",
            "See Who's Building Nearby",
            "How Big Is the Job? See It",
            "New Commercial Build-Outs",
            "New Home Starts, Weekly",
            "Free Weekly Permit Digest",
            "No Card Needed",
            "Contractor Name Attached",
            "Job Value on Every Lead",
            "Atlanta-Area Permits",
            "HVAC, Plumbing, Electrical",
            "Sorted Into Lead Types",
            "Get Permit Leads Free",
            "Find Builders to Sell To",
            "New Pulls: Permit Leads",
        ],
        "descriptions": [
            "Contractor, job value and street for every new permit. Built for suppliers and subs.",
            "Lumber, concrete, HVAC, glass, security: pick the kinds of work you sell to.",
            "Free every Monday. No card. Atlanta, Gwinnett, DeKalb, Alpharetta and Johns Creek.",
            "Call the builder the week the permit is issued, before your competitors do.",
        ],
        "keywords": [
            "construction leads for suppliers",
            "new construction projects atlanta",
            "commercial construction leads",
            "subcontractor leads",
            "building supply leads",
        ],
    },
]
NEGATIVES = [
    "how to get a building permit",
    "permit application",
    "permit cost",
    "permit office",
    "jobs",
    "hiring",
    "salary",
    "apply",
    "pdf",
    "form",
    "near me permit office",
    "homeowner",
]
SITELINKS = [
    ("Browse Atlanta permits", f"{SITE}/permits/ga/city-of-atlanta/", "This week's new permits", "Free, no sign-up"),
    ("Contractor leaderboards", f"{SITE}/leaderboards/", "Who pulls the most permits", "By county and trade"),
    ("Monthly market reports", f"{SITE}/reports/", "Permits by month and type", "Atlanta and Gwinnett"),
    ("Advertise to contractors", f"{SITE}/advertise/", "Sponsor the weekly digest", "Reach local builders"),
]
CALLOUTS = ["Free every Monday", "No credit card", "17 lead types", "Contractor attached", "Unsubscribe any time"]

# Reddit: headline up to 300 characters (shorter performs better), call-to-action button from Reddit's list.
REDDIT = [
    {
        "name": "general",
        "cta": "Sign Up",
        "url": landing("reddit", "general-atlanta", ATL),
        "headlines": [
            "Every new building permit in your area, sorted into leads: new homes, build-outs, demo, roofing "
            "and 13 more. Free every Monday, no card.",
            "We read Atlanta's city and county permit records so you don't have to. One free email a week with "
            "the address, job value and contractor.",
        ],
        "subreddits": ["r/Construction", "r/Contractor", "r/smallbusiness", "r/Atlanta", "r/sweatystartup"],
    },
    {
        "name": "dumpster",
        "cta": "Sign Up",
        "url": landing("reddit", "dumpster-atlanta", GWINNETT, ["job_site", "demolition"]),
        "headlines": [
            "Run a roll-off business? Get the new demolition, remodel and new-home permits near your yard every "
            "Monday, with the contractor's name. Free.",
            "Know which jobs need a dumpster before anyone calls. Free weekly permit leads for the Atlanta area.",
        ],
        "subreddits": ["r/sweatystartup", "r/smallbusiness", "r/Entrepreneur", "r/Construction"],
    },
    {
        "name": "roofing",
        "cta": "Sign Up",
        "url": landing("reddit", "roofing-atlanta", GWINNETT, ["roofing"]),
        "headlines": [
            "Every new reroof permit in your county, with job value and contractor, in one free email every Monday.",
            "Roofers and roofing suppliers: see who's roofing what in Atlanta, Gwinnett and DeKalb this week. "
            "Free, no card.",
        ],
        "subreddits": ["r/Roofing", "r/Construction", "r/Contractor"],
    },
    {
        "name": "suppliers",
        "cta": "Learn More",
        "url": landing("reddit", "suppliers-atlanta", ATL, ["new_homes", "commercial_buildouts"]),
        "headlines": [
            "Sell to builders? See every new permit in your area with the contractor and job value, free every Monday.",
            "HVAC, plumbing, electrical, low voltage: get the permits for the work you do, sorted and free.",
        ],
        "subreddits": ["r/HVAC", "r/Plumbing", "r/electricians", "r/lowvoltage", "r/Construction"],
    },
    {
        "name": "atlanta",
        "cta": "Sign Up",
        "url": landing("reddit", "atlanta-local", ATL),
        "headlines": [
            "Every new Atlanta-area building permit, in one free email every Monday: Atlanta, Gwinnett, DeKalb, "
            "Alpharetta and Johns Creek.",
        ],
        "subreddits": ["r/Atlanta", "r/Gwinnett", "r/Decatur", "r/Alpharetta"],
    },
]

LIMITS = {
    "headline": 30,
    "description": 90,
    "path": 15,
    "reddit": 300,
    "sitelink": 25,
    "sitelink_desc": 35,
    "callout": 25,
}


def check() -> list[str]:
    errors = []

    def over(kind, text):
        if len(text) > LIMITS[kind]:
            errors.append(f"{kind} over {LIMITS[kind]} ({len(text)}): {text}")

    for ad in GOOGLE:
        assert len(ad["headlines"]) == 15 and len(ad["descriptions"]) == 4, ad["group"]
        assert len(set(ad["headlines"])) == 15, ad["group"]
        for h in ad["headlines"]:
            over("headline", h)
        for d in ad["descriptions"]:
            over("description", d)
        for p in ad["path"]:
            over("path", p)
    for title, _, d1, d2 in SITELINKS:
        over("sitelink", title)
        over("sitelink_desc", d1)
        over("sitelink_desc", d2)
    for c in CALLOUTS:
        over("callout", c)
    for ad in REDDIT:
        for h in ad["headlines"]:
            over("reddit", h)
    return errors


def write():
    g = [
        "# Google Ads copy",
        "",
        "Generated by `source/ad_copy.py` (run it after editing; it checks the character "
        "limits). Import `responsive-search-ads.csv` with Google Ads Editor, or paste from here.",
        "",
    ]
    for ad in GOOGLE:
        g += [
            f"## Ad group: {ad['group']}",
            "",
            f"Final URL: `{ad['url']}`  ",
            f"Display path: /{'/'.join(ad['path'])}",
            "",
            "**Headlines** (max 30)",
            "",
        ]
        g += [f"{i}. {h} ({len(h)})" for i, h in enumerate(ad["headlines"], 1)]
        g += ["", "**Descriptions** (max 90)", ""]
        g += [f"{i}. {d} ({len(d)})" for i, d in enumerate(ad["descriptions"], 1)]
        g += ["", "**Keywords** (phrase match): " + ", ".join(f'"{k}"' for k in ad["keywords"]), ""]
    g += ["## Campaign-wide", "", "**Negative keywords:** " + ", ".join(NEGATIVES), "", "**Sitelinks**", ""]
    g += [f"- {t} → {u} ({d1} / {d2})" for t, u, d1, d2 in SITELINKS]
    g += [
        "",
        "**Callouts:** " + ", ".join(CALLOUTS),
        "",
        "## Display / Performance Max images",
        "",
        "In `images/`: each concept as landscape 1200×628, square 1200×1200 and portrait 960×1200, plus "
        "`logo-square-1200x1200.png` and `logo-wide-1200x300.png`. Use the matching ad group's headlines and "
        'descriptions; long headline: "Every new building permit in your area, sorted into leads. Free."',
        "",
    ]
    (OUT / "google" / "copy.md").write_text("\n".join(g))

    with open(OUT / "google" / "responsive-search-ads.csv", "w", newline="") as f:
        cols = ["Campaign", "Ad group", "Ad type", "Final URL", "Path 1", "Path 2"]
        cols += [f"Headline {i}" for i in range(1, 16)] + [f"Description {i}" for i in range(1, 5)]
        w = csv.writer(f)
        w.writerow(cols)
        for ad in GOOGLE:
            w.writerow(
                [
                    "New Pulls - Search - Atlanta",
                    ad["group"],
                    "Responsive search ad",
                    ad["url"],
                    *ad["path"],
                    *ad["headlines"],
                    *ad["descriptions"],
                ]
            )

    r = [
        "# Reddit Ads copy",
        "",
        "Generated by `source/ad_copy.py`. Images are in `images/`: 1080×1080 (feed), "
        "1080×1350 (feed, taller) and 1200×628. Turn comments on and answer them; Redditors ask questions.",
        "",
    ]
    for ad in REDDIT:
        r += [
            f"## {ad['name'].title()}",
            "",
            f"Destination: `{ad['url']}`  ",
            f"Call to action: {ad['cta']}  ",
            f"Images: `images/{ad['name']}-*.png`  ",
            "Subreddits: " + ", ".join(ad["subreddits"]),
            "",
            "Headlines:",
            "",
        ]
        r += [f"- {h} ({len(h)})" for h in ad["headlines"]]
        r += [""]
    (OUT / "reddit" / "copy.md").write_text("\n".join(r))


if __name__ == "__main__":
    problems = check()
    if problems:
        raise SystemExit("\n".join(problems))
    write()
    print("ok")

"""Write the Atlanta Google Ads campaign as Google Ads Editor CSVs, checking Google's length limits.

Usage: python docs/google-ads/generate.py docs/google-ads
"""

import csv
import sys

out = sys.argv[1]
CAMPAIGN = "Atlanta - Permit leads - Search"
D = "https://newpulls.com"
ATL = "City+of+Atlanta%2C+GA"
groups = {
    "Construction leads": {
        "url": f"{D}/free/?area={ATL}",
        "path": ("atlanta", "leads"),
        "keywords": [
            "construction leads atlanta",
            "construction leads georgia",
            "contractor leads atlanta",
            "commercial construction leads",
            "residential construction leads",
            "construction project leads",
            "construction bid leads",
            "subcontractor leads",
        ],
        "headlines": [
            "Atlanta Construction Leads",
            "New Pulls: Permit Leads",
            "New Permits Every Morning",
            "See Who Pulled a Permit",
            "Contractor Name on Every Lead",
            "Free Weekly Lead Digest",
            "Address, Value and Contractor",
            "Leads Sorted by Your Trade",
            "Gwinnett, Atlanta and More",
            "No Card. Start Free.",
            "Beat Competitors to the Job",
        ],
        "descriptions": [
            "New building permits from Atlanta, Gwinnett and more, sorted by the work you sell to.",
            "Know about jobs before your competitors. Address, job value and contractor. Free weekly.",
            "Pick your area and lead types. Pro adds daily emails and contractor phone numbers.",
            "17 lead types: new homes, build-outs, demolition, pools, roofing, HVAC and more.",
        ],
    },
    "New construction": {
        "url": f"{D}/permits/ga/city-of-atlanta/new-homes/",
        "path": ("new-homes", "atlanta"),
        "keywords": [
            "new construction projects atlanta",
            "new home construction leads",
            "builder leads atlanta",
            "new residential construction list",
            "homebuilder leads",
            "new construction leads",
        ],
        "headlines": [
            "New Home Permits in Atlanta",
            "Builder Leads Every Week",
            "Which Builders Are Building",
            "New Homes, Address and Value",
            "Free Weekly New-Home Leads",
            "Sell to Homebuilders First",
            "Framing and Drywall Leads",
            "Contractor Name Included",
        ],
        "descriptions": [
            "Every new home permit in your area: the builder, the address and the job value.",
            "Drywall, framing, cabinets, flooring: reach homebuilders the week they pull permits.",
            "Free weekly digest for one area. Pro: daily, every area, builder phone numbers.",
        ],
    },
    "Permit data": {
        "url": f"{D}/permits/ga/city-of-atlanta/",
        "path": ("permits", "atlanta"),
        "keywords": [
            "building permit data atlanta",
            "building permit list atlanta",
            "new building permits report",
            "building permits issued list",
            "building permit leads",
            "permit data for contractors",
        ],
        "headlines": [
            "Atlanta Building Permit Data",
            "Permits Issued This Week",
            "Updated Every Morning",
            "Building Permit Leads",
            "Contractors and Job Values",
            "Export to CSV with Pro",
            "New Pulls: Fresh Permits",
            "59+ Cities and Counties",
        ],
        "descriptions": [
            "Building permits from city and county portals, cleaned up and sorted into leads daily.",
            "Browse the last 30 days free, then get new permits by email. No card needed.",
            "Address, job value and contractor on every permit. Pro adds phones and CSV export.",
        ],
    },
    "Job-site services": {
        "url": f"{D}/free/?area={ATL}&target=job_site",
        "path": ("job-site", "leads"),
        "keywords": [
            "dumpster rental leads",
            "roll off dumpster leads",
            "portable toilet leads",
            "construction cleanup leads",
            "temporary fence leads",
            "equipment rental leads",
        ],
        "headlines": [
            "Dumpster Leads in Atlanta",
            "Jobs Starting This Week",
            "Demo and New Build Permits",
            "Call Contractors First",
            "Free Weekly Job-Site Leads",
            "Roll-Off Leads by Area",
            "Contractor on Every Lead",
            "No Card. Start Free.",
        ],
        "descriptions": [
            "Demolition, new builds and remodels that need dumpsters, toilets and fencing. Weekly.",
            "See which contractors are starting jobs near you and call before anyone else does.",
            "Free for one area. Pro: daily leads, every area and contractor phone numbers.",
        ],
    },
    "Commercial build-outs": {
        "url": f"{D}/permits/ga/city-of-atlanta/commercial-buildouts/",
        "path": ("commercial", "atlanta"),
        "keywords": [
            "tenant improvement leads",
            "commercial remodel leads",
            "commercial build out leads",
            "new business leads atlanta",
            "tenant finish permits",
            "commercial renovation leads",
        ],
        "headlines": [
            "Commercial Build-Out Leads",
            "New Tenants Moving In",
            "Tenant Improvement Permits",
            "Sell IT, Security, Signage",
            "Atlanta Build-Outs Weekly",
            "Contractor and Job Value",
            "Free Weekly Build-Out Leads",
            "Reach New Businesses First",
        ],
        "descriptions": [
            "Every commercial build-out permit: a new business moving in that needs vendors.",
            "IT, security, signage, furniture, janitorial: meet tenants before they open.",
            "Free weekly for one area. Pro adds daily emails, phones and CSV export.",
        ],
    },
}
negatives = [
    "how to",
    "apply",
    "application",
    "cost",
    "fee",
    "fees",
    "price of permit",
    "requirements",
    "do i need",
    "homeowner",
    "inspection",
    "inspector",
    "lookup",
    "look up",
    "search my",
    "status",
    "form",
    "forms",
    "jobs",
    "salary",
    "career",
    "hiring",
    "template",
    "renew",
    "expired",
    "contractor license",
    "test",
    "exam",
    "class",
    "near me permit office",
]
problems = []
for g, d in groups.items():
    problems += [f"{g}: headline {h!r} is {len(h)} chars" for h in d["headlines"] if len(h) > 30]
    problems += [f"{g}: description {t!r} is {len(t)} chars" for t in d["descriptions"] if len(t) > 90]
    problems += [f"{g}: path {p!r}" for p in d["path"] if len(p) > 15]
if problems:
    sys.exit("\n".join(problems))
with open(f"{out}/keywords.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Campaign", "Ad group", "Keyword", "Criterion Type"])
    for g, d in groups.items():
        for k in d["keywords"]:
            w.writerow([CAMPAIGN, g, k, "Phrase"])
with open(f"{out}/negative-keywords.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Campaign", "Keyword", "Criterion Type"])
    for k in negatives:
        w.writerow([CAMPAIGN, k, "Campaign negative phrase"])
with open(f"{out}/ads.csv", "w", newline="") as f:
    hmax = max(len(d["headlines"]) for d in groups.values())
    w = csv.writer(f)
    w.writerow(
        [
            "Campaign",
            "Ad group",
            "Ad type",
            *[f"Headline {i}" for i in range(1, hmax + 1)],
            *[f"Description {i}" for i in range(1, 5)],
            "Path 1",
            "Path 2",
            "Final URL",
        ]
    )
    for g, d in groups.items():
        hs = d["headlines"] + [""] * (hmax - len(d["headlines"]))
        ds = d["descriptions"] + [""] * (4 - len(d["descriptions"]))
        w.writerow([CAMPAIGN, g, "Responsive search ad", *hs, *ds, *d["path"], d["url"]])
print(sum(len(d["keywords"]) for d in groups.values()), "keywords,", len(negatives), "negatives,", len(groups), "ads")

# Metro Atlanta permit scrapers

Fetches building permits from public Metro Atlanta sources into one normalized format (CSV and JSON Lines).
The list of sources and their status is tracked in the *Metro Atlanta permit sources to scrape* sheet.

## Sources

| Key | Jurisdiction | How | Status |
| --- | --- | --- | --- |
| `atlanta_arcgis` | City of Atlanta | ArcGIS REST query of the `Building_Permit_latest` layer (the city's Building Permit Tracker) | Working, but **historical only**: permits opened 2022-09-20 to 2026-01-29; the layer stopped updating on 2026-01-29 |
| `atlanta_accela` | City of Atlanta | Accela Citizen Access search, one day per search | Working, current |
| `gwinnett_accela` | Gwinnett County (unincorporated) | Accela search by permit type, newest first, until past `--since` | Working, current. The results grid has no address column |
| `cobb_accela` | Cobb County (unincorporated) | Accela | **Blocked**: Cobb's portal requires signing in to search Building records |

All three Accela agencies are on `aca-prod.accela.com` (`ATLANTA_GA`, `GWINNETT`, `COBBCO`; `cobbca.cobbcounty.org` redirects there).

## Setup

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
```

## Usage

```bash
python -m permits sources                                  # list sources
python -m permits fetch atlanta_accela                     # last 7 days
python -m permits fetch atlanta_accela --since 2026-11-01 --until 2026-11-15 -v
python -m permits fetch gwinnett_accela --since 2026-11-20
python -m permits fetch atlanta_arcgis --all               # the whole historical layer (~36k rows, ~20 s)
```

Output goes to `data/` (ignored by git), as `<source>_<since>_<until>.csv` and `.jsonl`.
Files are written as `.partial` and renamed when the fetch finishes; a fetch that fails midway keeps its `.partial` files.

### Fields

`source, jurisdiction, record_id, record_type, status, opened_date, status_date, address, name, description, job_value, parcel, latitude, longitude, url`

Not every source fills every field: Accela search grids have no job value, parcel or coordinates, and Gwinnett's has no address.
The JSON Lines file also has `raw`, the record exactly as the source returned it.

## How the Accela scraper works

Accela Citizen Access is an ASP.NET WebForms site. A search is a postback of the search form with
`__EVENTTARGET` set to the search button. Results come back 10 to a page, and each next page is a
postback to the grid's "Next >" link carrying the current page's view state. Postbacks must send
`Referer` and `Origin` headers or ACA rejects them as cross-site request forgery.

- **Atlanta** has Start/End date fields, so the scraper runs one search per day (about 140 records and
  30 seconds a day). Paging continues past the "100+" shown in the grid header.
- **Gwinnett** has no date fields. The scraper searches each commercial permit type in
  `permits/sources.py` and pages back until a whole page is older than `--since`.
- The "Download results" export did not return a file when called outside a browser, so the scraper reads the grid.

Requests are spaced 1.5 s apart for Accela and 0.5 s for ArcGIS, with retries and backoff.

## Development

```bash
ruff check . && ruff format --check .
pytest
```

The tests run offline against synthetic fixtures in `tests/fixtures/` that copy ACA's markup.

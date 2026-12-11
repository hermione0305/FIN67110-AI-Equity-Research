---
name: spinoff-seeker
description: Find and verify US spinoffs from EDGAR Form 10 registrations, exchange certifications and parent distribution filings; keep an evidence registry, retrieve regular-way post-distribution closes, and produce a reproducible factor screen and watch list.
---

# Spinoff seeker

Use the project implementation at [spinoff_seeker/seeker.py](../../../spinoff_seeker/seeker.py),
its editable [factors.json](../../../spinoff_seeker/factors.json), and
[offline tests](../../../spinoff_seeker/tests/test_seeker.py).
Run commands from the FIN67110 project root. This skill does not invoke the
Lab 04 analysts or Purdue, and does not replace the desk's `--price` option.

## Run and review

Accept a distribution start date in ISO format. First run:

```sh
.venv/bin/python -B spinoff_seeker/run_tests.py
```

Then, when the user requests a live screen:

```sh
.venv/bin/python -B -m spinoff_seeker.seeker 2026-01-01
```

The default discovery range starts in 1994 so registrations earlier than the
requested distribution start are not silently excluded. This can require a
large, slow scan of quarterly indexes and filings. A user may deliberately set
`--discovery-start YYYY-MM-DD` to narrow registration discovery; preserve that
coverage limit in the report. Never describe a narrowed or failed scan as an
exhaustive list. Current quarterly indexes can lag the current business day.

Read only `SEC_USER_AGENT` from project `.env`. The SEC client sends it on every
request, including redirects, permits only SEC HTTPS origins, and spaces serial
requests by at least 0.6 seconds (below the SEC's 10 requests/second ceiling).
Do not add parallel SEC workers or external retries that bypass this throttle.
No model API or price-provider key is needed. For the live exchange calendar,
use the existing optional Lab 06 requirements if not installed:

```sh
.venv/bin/python -m pip install -r requirements_lab06.txt
```

Each run gets a fresh timestamped folder under `spinoff_runs/`, with input and
factor snapshots, original cached EDGAR responses and their retrieval manifest,
normalized source documents, registry, screen results and report. Preserve earlier
runs. The report starts with run, price-data and EDGAR-index dates; every quoted
price retains its trading date. Its last line must be exactly:

screens, not recommendations

## Evidence decisions

Inspect the Form 10 and amendments, each form's EDGAR index and its filing-folder
index, and the supporting primary documents and exhibits. Locate the information
statement rather than treating a reference to one as proof it was read. Keep
parent name and CIK, distribution ratio, record date and distribution date, with
filing/accession, document URL, section, quote and line for each fact. Blank means
missing, never zero or an estimated value. Conflicting same-date disclosures are
missing until resolved by actual evidence.

The deterministic extractor deliberately accepts narrow explicit-language patterns.
It cannot read every information-statement layout or ownership table. Examine its
saved source documents for missing fields; do not invent a value to improve coverage.
Company identity resolution uses an exact SEC-listed parent name, not a fuzzy match.
A failure to resolve the parent CIK is a limitation, not evidence of no parent.

Drop registrants with no inspected information statement, explicit fund status,
or explicit existing-share registration without distribution. Record each reason
and filing. Failed inspection cannot establish absence; keep it flagged for
review. A later verified parent distribution filing can rescue an earlier drop.
Use the parent CIK to inspect the parent's 8-Ks and require the new company's name
in its completed-distribution statement; a different subsidiary's distribution
must not count. Keep CERT as listing approval. Use a post-distribution 10-Q,
10-K or Form 4 from the new company's own list as the requested trading proxy.
That proxy does not establish liquidity or the exact first trade.

Keep registered/listing-approved names without trading evidence on the separate
watch list. Trading names are in their window on calendar days 1 through 90
(default), inclusive, after distribution; later names are past their window.
Names with a missing record or distribution date are unranked with reasons.
An unverified US listing or parent distribution also prevents a final ranking.

Use `closing_price.first_close_after`, not a new price downloader. It selects the
first scheduled regular session with a trading DATE strictly after distribution,
then asks the existing Stock Analysis reader for that exact date's Close column.
Do not use the distribution day's close, a when-issued ticker, Adj. Close, a later
available close, or a price without a trading date. If the first required close
is missing, leave price and derived market cap missing. Historical window limits
and unrecognized exchange listings must remain visible.

## Scores and changes

Factor concepts are attributed, as requested, to Greenblatt, Chapter 3. The 50/30/20
weights, scoring formula and 90-day window are this screen's configured rules;
do not imply the book supplies those exact numerical settings.

- Small market cap: first post-distribution Close times explicitly disclosed
  shares outstanding at separation. Smaller is better, weight 50.
- Insider ownership: the disclosed beneficial-ownership percentage of directors
  and executive officers as a group. Higher is better, weight 30. Do not sum
  individuals or choose among ambiguous before/after or multi-class columns.
- Management equity incentives: explicit separation awards tied to the new
  company's own shares score 1; explicit no awards score 0; insufficient
  disclosure is missing. Higher is better, weight 20. Parent-only or speculative
  awards do not establish this input.

Directions, weights and window length are editable in factors.json. Continuous
factor scores use the tie-adjusted percentile formula printed in the report;
weights multiply factor scores without rescaling. Per-factor cohorts do not
change when an unrelated factor is missing or its weight becomes zero. Every
factor input, source, normalized score, weight and points must remain visible.
A zero-weight factor contributes zero points even when its input is missing.
Never substitute zero for missing positive-weight inputs.

To test a weight change against IDENTICAL saved inputs, edit a copy of the factor
file and replay the registry. The saved as-of date is retained:

```sh
.venv/bin/python -B -m spinoff_seeker.seeker 2026-01-01 --registry-input spinoff_runs/SAVED_RUN/registry.json --factors PATH_TO_FACTORS.json
```

This mode makes no EDGAR or price requests. Add/change the test before changing a
screening rule. Use invented companies, prices and filings. Run the socket-blocked
regression suite after edits. Passing offline tests does not establish live
coverage or source availability. Report genuine missing evidence and retrieval
failures, even if no names qualify.

SEC references: https://www.sec.gov/about/developer-resources and
https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data

# FIN67110 - AI Equity Research

Course: Mastering AI for Finance
Purdue University - Fall 2026

This repository contains my coursework and AI-assisted equity research projects.

## Course checkpoints

| Checkpoint | Materials |
| --- | --- |
| [Checkpoint 4 · Week 7](WEEK_7/) | Team 7 product manual, client decision log, individual contributions, Kroger report and signed audit |
| [Checkpoint 3 · Week 6](https://github.com/hermione0305/FIN67110-AI-Equity-Research/tree/47cef0bc9284c5d26448ec60a87bb7f507b69cfd/WEEK_6) | Team 7 proposal and Analog Devices live report |
| [Checkpoint 2](checkpoint_evidence/lab04_checkpoint2/) | Costco verifier test and saved evidence |
| [Checkpoint 1](https://github.com/hermione0305/FIN67110-AI-Equity-Research/blob/47cef0bc9284c5d26448ec60a87bb7f507b69cfd/NFLX_fallback_report.md) | Netflix fallback report and partner spot-check |

Earlier course files are in the [coursework archive branch](https://github.com/hermione0305/FIN67110-AI-Equity-Research/tree/coursework-archive).

To run the desk, see [Checkpoint 4 quick start](#checkpoint-4-quick-start).

## We own

Our team owns the spin-off screen's market-cap sensitivity check.

The seeker runs in screen mode, the worksheet reads the saved team output through a pipeline join, and the hook checks each stage's output.

## Tools
- Python
- OpenAI Codex CLI
- Google Antigravity CLI
- Orca

## Research
Equity research, financial statements, earnings analysis, and AI coding agents.

For a clean clone, follow [Lab 08 setup](LAB08_SETUP.md), including the complete dependency install and local credential setup.

## Checkpoint 4 quick start

Read [Team 7’s Checkpoint 4](WEEK_7/) for the manual, client decision log,
individual contributions and workshop demo.

Run these commands from the repository root with Python 3.12. On macOS:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements_lab08.txt
if [ ! -f .env ]; then cp .env.example .env; fi
```

On Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements_lab08.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Set `GOOGLE_API_KEY` or `GEMINI_API_KEY` to your Google AI Studio key and
`SEC_USER_AGENT` to your name and Purdue email in `.env`. The Desk also supports
Purdue GenAI with `--provider purdue` and `API_KEY` in a local Purdue `.env`.
Replace `TICKER` with the U.S. issuer you want to analyze. The desk fetches
required filings and XBRL facts from EDGAR when a local packet is unavailable.

When a saved report is open in the local UI, **AI report chat** can answer
questions using that report. Choose Gemini or Purdue GenAI; the question and
report text are sent to the selected provider using its locally configured key.
Answers show only quotations that
exactly match the saved report; the assistant cannot browse, create a new
recommendation, or change the report. Chat history stays in the current browser
page and is not written to the run folder.

```bash
.venv/bin/python -u -B desk.py TICKER
```

On Windows, run `.venv/Scripts/python.exe -u -B desk.py TICKER`.

For a dated market-price lookup, add the ticker's EDGAR acceptance timestamp
(including the time-zone offset) and exchange calendar. For an independently
obtained LSEG close, use `--price PRICE` and keep the dated receipt with the run.

On macOS:

```bash
.venv/bin/python desk.py TICKER --price-cutoff 2026-12-02T16:06:37-05:00 --price-calendar NYSE
```

For an audited provider cross-check run, configure `FINANCIAL_DATASETS_API_KEY`
or `FINANCIAL_DATASETS_PROFESSOR_API_KEY`, `LSEG_APP_KEY`, and `SEC_USER_AGENT`
in a local source `.env`, then run:

```bash
.venv/bin/python desk.py NVDA --provider gemini --env-file .env \
  --source-env-file .env --fetch-crosschecks --live-sec
```

This saves Financial Datasets quarterly statements and daily prices plus the
LSEG Workspace close response under the run's `inputs/provider_sources/`.
When LSEG returns a dated close, the Desk saves it as the run's reference-price
receipt. Financial Datasets is retained as a structured-data cross-check;
SEC EDGAR remains authoritative for filed text and claim verification. Failed
provider requests are recorded as unavailable and are not silently replaced.
Set up the isolated LSEG reader once with `uv sync --project lseg_reader`.

To enable the same sources in the local interface, configure the source `.env`
and start the UI with:

```bash
.venv/bin/python lab05_page.py --env-file .env --source-env-file .env --fetch-crosschecks
```

If Purdue GenAI uses a separate `.env`, add `--purdue-env-file .env.purdue`;
the UI's provider selector then routes each Desk or AI report chat request to the
selected model without fallback.

On Windows PowerShell:

```powershell
.venv/Scripts/python.exe desk.py TICKER --price-cutoff 2026-12-02T16:06:37-05:00 --price-calendar NYSE
```

The desk uses the last completed regular session as of that cutoff and saves
the provider receipt at `inputs/closing_price.json`. If you obtained an
independent close, use `--price PRICE` and retain the dated source with the
run evidence. Quarterly mode does not annualize quarterly EPS for P/E.

### EDGAR inputs and run status

The desk requests the required public SEC files and records their URLs and
checksums in the run's `sec_cache/`. The team reviews its draft before the
worksheet starts. `Run status: completed` means the full report and worksheet
are in `final_report.md`. When the team draft still needs review but the SEC
facts can be reproduced, `completed_with_limitations` writes a financial
summary and worksheet to `final_report.md`. It labels any generated view as
provisional and states that the client recommendation is withheld. The original
draft and all verification marks remain in `team/`. `status.json` separates
`research_report_status` from `client_recommendation_status`, lists worksheet
blockers, and keeps `client_view: withheld` until a person reviews and signs off.
Use `--mode quarterly` to use the latest original `10-Q` for XBRL
facts. If a newer Item 2.02 `8-K` earnings release exists, the desk also reads
its Exhibit 99.1 in a separate reported-quarter lane. It keeps release figures
separate from the 10-Q XBRL facts and does not substitute older 10-Q values for
the latest release when the release cannot be parsed.
Pass `--env-file PATH` to use an existing private configuration file.

For class, use the [presentation rehearsal and pass gate](WEEK_7/FINAL_PRESENTATION.md).
Run `python -B demo_review.py RUN_FOLDER` to inspect the saved report checks and valuation blockers before presenting a client view.

### Local SEC inputs

To reuse a saved packet, put it in `sec_inputs/TICKER/` for the browser or CLI,
or pass `--reuse-sec-inputs PATH_TO_PACKET` in the CLI. Update the packet before
running a newer release, or use `--live-sec` to skip it for a single CLI ticker.

The packet contains the issuer identity in `company.json` (`ticker`, `title`,
and `cik_str`), the saved filing-history rows in `filings.json` (an array in
the format saved by the original desk), and `companyfacts_raw.json`. Include
the original filing indexes, primary documents and earnings exhibit needed
for the selected mode. Map each exact SEC URL to the saved relative filename
in `filing_files.json`, then build the checksum manifest locally:

```bash
.venv/bin/python sec_reuse.py sec_inputs/TICKER
```

On Windows, use `.venv/Scripts/python.exe` in place of `.venv/bin/python` here
and in the examples below.

The desk can also reuse exact, checksum-validated filing documents from earlier
runs in the same output directory. Use `--archive-cache-from PATH_TO_RUN` to
include another run's archive. Fresh runs fetch missing SEC responses from EDGAR.
Purdue model calls and the optional market-price lookup are separate from SEC input.

To repeat the spin-off weight comparison without downloads, run
`.venv/bin/python -m spinoff_seeker.sensitivity PATH_TO_REGISTRY --start-date YYYY-MM-DD --factors PATH_TO_FACTORS`
with the saved run's start date and factor file.

## Integrated desk and local Lab 05 page

Run the fixed desk pipeline from this project folder:

```bash
.venv/bin/python -u -B desk.py TICKER
.venv/bin/python -u -B desk.py screen --registry PATH_TO_REGISTRY_JSON
.venv/bin/python -u -B desk.py --replay runs/live/SAVED_DESK_RUN
```

`desk.py` uses code, never a model, to run the seeker first for `screen`, rescore a saved registry,
select the first ranked ticker, run the agent team, and then
launch the worksheet. A typed ticker uses the latest saved seeker registry; it
does not start another market scan. `--registry PATH` selects an explicit saved
registry. A ticker absent from that registry gets `not applicable` spinoff parts
while the remaining parts run normally. An empty ranked screen has no ticker:
the command saves `not applicable` and does not invent a research subject.

The integrated command defaults to `--mode auto`: use annual mode if an original
10-K exists, otherwise use quarterly mode. `--mode annual` and `--mode quarterly`
remain available. The original `equity_desk.py` default remains annual. Optional
`--price` is a user input, not a fetched closing price. For a saved screen, the default distribution start is the registry's as-of
date minus the configured window. Use `--start-date YYYY-MM-DD` to override it.

One `runs/live/TICKER_<command-start-date-time>_<id>/` folder contains `seeker/`,
`skill/`, `team/`, `worksheet/`, `sec_cache/` and the final report. A screen's
temporary `SCREEN_...` folder is renamed after selection, preserving the command
start time. An empty screen keeps `SCREEN_...`. Immutable SEC responses are
checksum-validated and shared by all parts. A saved complete submission can
also supply an exhibit without another download. Historical seeker caches can supply saved filing documents. `--reuse-sec-inputs PATH` imports
the existing per-issuer SEC input format. No component creates a separate
legacy output run outside this common folder.

The Research Analyst receives `team/seeker_output.txt` as a saved skill file,
with its hash and original line numbers. Its numeric claims must be literal
excerpts; it cannot introduce a calculation from that file. The skill output is
identified as skill output, not relabeled as an SEC filing.

The **worksheet pipeline join** is `team/worksheet_input.json`. The completion
adapter writes it after the team passes verification or the desk reproduces
the SEC facts for a limited financial summary. The worksheet reads that saved
output plus `team/facts.json` and the saved raw facts. It never
fetches a filing or calls a model. The project contained a reviewed worksheet
Markdown file but no executable worksheet, business-output hook or Lab 05 page
source; the new project-local adapters are `integrated_desk/worksheet.py`,
`integrated_desk/hook.py` and `lab05_page.py`.

`worksheet_rules.json` contains editable method inputs from that reviewed
worksheet. Annual owner cash flow is net income plus explicitly supported
depreciation minus capital spending, all matched to saved annual evidence.
Quarterly amounts are never annualized. Missing depreciation, separation,
ownership, price, liquidity or per-share valuation inputs remain unavailable.
The adapter does not copy company-specific values or investment judgment from
the reviewed example. This join is not a replacement for completing those
missing worksheet inputs with reviewed evidence.

The output hook checks every component-produced file at each part boundary,
including failed parts' partial outputs, and checks the final report. It checks
credentials, JSON integrity, completed team verification, worksheet arithmetic
against saved inputs, and the exact final-report join. Hook-internal receipts
live under `.desk_audit/`; they are not recursively passed back into the hook.
`final_report.md` lists all read/cited filing accessions on its first line
(including saved registry excerpts, distinguished in `filings_read.json`),
followed by either the verified team report or the limited financial summary,
and then the worksheet. Each part and the hook print their elapsed seconds.
A blocking failure preserves `status.json`, logs and the run folder.

Offline replay verifies sealed input hashes, forbids network access, rechecks
the team report using identical completed cached semantic packets or reproduces
the limited financial summary from saved SEC facts. Replay reruns the worksheet
and rebuilds the join. It neither starts the
seeker nor calls a model/tokenizer service. The command fails if the resulting
final report is not byte-identical. Replay uses a new `runs/replay/` folder and
does not overwrite the source run. `--team-run PATH` is an offline adoption
option for an existing passing team run; its identity and cached verification
must be reproducible before the worksheet starts.

Start the project-local Lab 05 page:

```bash
.venv/bin/python -u -B lab05_page.py
```

Open `http://127.0.0.1:8080`. Its run button calls the same `desk.py` command with
an argument array, and displays the final report when the command completes.
`Open latest saved report` displays a sealed completed result without starting
research. Use `--output runs/practice` to inspect practice runs. No keys are
sent to the browser. This is a local page; no existing hosted Lab 05 source was
available in the repository or connected Sites account.

From an open report, choose **Print / Save as PDF** for a print-ready decision
snapshot and report. In the browser print dialog, select **Save as PDF**. The
export includes the report status, recommendation, threshold scenario, saved
price receipt (when available), valuation assumptions, and decision blockers.
Edited prices and valuations are labeled as scenarios; they cannot establish a
client action or change the saved recommendation.

Run the integrated offline tests:

```bash
.venv/bin/python -B -m unittest -v test_integrated_desk
```

## Lab 04: fixed CrewAI agent team

This section documents the standalone Lab 04 command, `equity_desk.py`, which
can download SEC filings. Use `desk.py` or the Lab 05 page for Checkpoint 4.

Checkpoint 2 evidence is in [checkpoint_evidence/lab04_checkpoint2](checkpoint_evidence/lab04_checkpoint2/README.md).
The seeded diluted EPS test passed: the Verifier marked $21.76 wrong and corrected
it to the saved 10-K value of $20.76 per share for the year ended August 30, 2026.
The full report still needs review: 59 numerical claims remain unresolved.

Use Python 3.10–3.13. From this folder:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Run the team with a ticker, peers, and an example USD price:

```bash
.venv/bin/python equity_desk.py COST --peers WMT,TGT,BJ --price 1000
```

The tickers and price are example inputs. No company is hardcoded in the Python
implementation. Omit `--peers` or `--price` if not available. P/E is unavailable
without a price. Peers accept commas or spaces. All runs include verification.
There is no `--data-only`, `--step`, or skip-verification option in this CLI.

For a quarterly practice run, add `--mode quarterly`. Annual mode remains the
default. Quarterly mode selects the latest original 10-Q, uses its actual
business-description note and Item 2 MD&A, and matches allowlisted XBRL facts
to that accession and its exact non-dimensional start/end contexts. Quarter
and year-to-date records are separate. Missing or ambiguous facts stay
unavailable. Quarterly EPS is not used for annual P/E, and comparable prior-year
equity is not used as beginning-of-quarter equity for ROE. No annualization is
performed. The graph, two-call role limits and mandatory Verifier still apply.

`--reuse-sec-inputs PATH` can reuse one issuer's saved `company.json`,
`filings.json` and `companyfacts_raw.json`. Checksum-validated document responses
can be supplied by `sec_cache_manifest.json` in that folder. The new run saves
the reuse provenance in `sec_reuse.json`. Only missing SEC responses are fetched;
existing input folders and failed runs are preserved.

```bash
.venv/bin/python -u -B equity_desk.py TICKER --mode quarterly --reuse-sec-inputs PATH
```

Set `API_KEY` and `SEC_USER_AGENT` in the existing `.env` beside `equity_desk.py`.
The key authenticates only to Purdue GenAI Studio via the OpenAI-compatible Python
SDK. It is not added to graph state, model input, or audit files. SEC requests use `SEC_USER_AGENT`, including
retries and redirects. Verify-only needs `API_KEY` and does not contact the SEC.
`purdue_genai.json` selects `gpt-oss:120b`, confirmed available to this account.
The base URL is `https://genai.rcac.purdue.edu/api`, and the model endpoint is
`/chat/completions`. The SDK default `/v1` and the Responses endpoint are not used.
Provider retries are disabled to keep one request per visit. No paid-provider
fallback is configured or permitted. See `PURDUE_MODELS.md` for all discovered IDs.

The graph is `EquityTeamFlow` in `desk_flow.py`:

```text
Steps -> Research Analyst -> Financial Analyst -> Investment Advisor
      -> Strategy Manager -> Verifier
```

These are CrewAI Flow `@start`/`@listen` edges. There is no model router, hierarchical
crew, delegation, shared model conversation, or persistent memory. Direct Chat Completions SDK
calls inside Flow methods keep each analyst/Manager visit to one model call. The
mandatory Verifier node makes one model call per bounded semantic batch. Each role gets
only its JSON `task`, `context`, and `expected_output` packet. Its instructions
come from its own file in `roles/`. `roles/verifier.md` supplies verifier instructions.
The scaffold created by `crewai create flow desk_team` forwards to this graph.

The Steps node runs seven actual CrewAI `BaseTool` objects in order:

1. Resolve ticker to CIK from SEC's ticker list.
2. Read current and archived submissions, select the latest original 10-K and
   10-Q and latest 8-K whose document contains Item 2.02, and read Accepted times
   from the EDGAR index pages.
3. Download those filings and Exhibit 99.1; save sources and plain text.
4. Select annual facts and prior-year facts, with tags, dates, units and filings.
5. Calculate revenue growth, operating margin, return on average equity,
   debt/equity, free cash flow, and annual-EPS P/E in Python.
6. Locate quarter revenue and diluted-EPS lines and their nearby context.
7. Fetch peer facts and operating margins using the same calculation.

The Financial Analyst must select and cite four separate quarter metrics from
saved Step 6 evidence: latest-quarter total revenue, comparable prior-year quarter
total revenue, Python-calculated revenue growth, and GAAP diluted EPS. The report
renders them in a quarter block with duration, dates, displayed units, original
release lines and period/unit headers. Annual and YTD columns are not substitutes.
Explicit week counts permit inclusive start dates calculated in Python and labeled
as derived; otherwise an unstated start date remains unstated. Ambiguous tables,
missing total revenue, or adjusted-only EPS remain unavailable and fail review.
These records are saved in `quarterly_facts.json` and copied by verify-only.

Peer P/E assertions require cited Python P/E results backed by saved prices and
annual diluted EPS for both subject and peers. Unsupported assertions are saved
in a withholding audit and removed before the Advisor receives the analyst output.
Peer margins and EPS alone do not support a P/E comparison. This quarter-coverage
change has only offline validation; existing reports and run results are unchanged.

Line citations now distinguish `filing_period_end` from each numerical value's
own period. The compiler binds original token offsets to table columns, keeping
their year/date headings, explicit fiscal-calendar mapping and durations as
`period_evidence`. Explicit filing-text dates and separately dated comparison
clauses can also establish a period. A filing's current year is never a fallback.
Repeated values without a unique location, relative or conflicting headings,
and year-only quarters without explicit end dates remain unsupported.

The Verifier independently rebuilds periods from the saved filing text. A wrong
declared period or duration still fails, as does a prose claim that contradicts
the source period. This binding change is offline-tested only and does not
rewrite earlier reports or marks.

Step 4 chooses among the four supported US-GAAP USD revenue tags by newest
annual period end, then by candidate order to break ties. Annual duration facts
must come from 10-K/10-K/A and span 300–400 days inclusive. Revenue fixes the
current and prior fiscal-year windows for every concept. Latest-filed matching
comparatives are used. Missing values are unavailable, never zero. Custom tags
are not inferred, and peer fiscal calendars can differ.

The Research Analyst receives only Business, MD&A and the earnings release,
with original text line numbers. A short Item 7 that incorporates an annual
report causes the desk to fetch Exhibit 13 and identify its MD&A. An unidentifiable
section is reported as missing instead of substituting unrelated text.

The Financial Analyst receives annual facts, Python ratios, quarter source lines,
peer facts, accounting definitions, and the user price. All supported extra ratios
are precomputed by the graph calculator: net margin, cash-flow/net-income
conversion and capex/revenue, for current/prior periods and subject/peers. The
model cannot run tools or perform arithmetic. It selects metric IDs and quotes;
Python supplies the numbers and equations. Selected input tags and definitions
are included so GAAP/non-GAAP, total/continuing operations, debt including/excluding
current maturities and equity with/without noncontrolling interests can be checked.

The Investment Advisor receives only the two analyst outputs. It returns a thesis,
Buy/Hold/Sell, and one deciding metric ID. It cannot introduce a target or cutoff.

The Manager checks exactly these parts:

- Overview
- Market Positioning and Growth Outlook
- Valuation Insights
- Future Developments and Strategic Recommendations
- Investment Recommendation

Failed parts map to fixed owners in code. Inside the Manager node, one bounded
repair block visits Research, Financial, then Advisor in that fixed order, calling
only roles needing repair. Changed analyst output refreshes the Advisor once.
The Manager can make one final check, then Python compiles the report. No role
runs more than twice. A model returns checks, never a next-node name. The primary
graph order is the same on every run. The Manager has one bounded repair pass;
the mandatory Verifier node schedules its own bounded semantic batches in code.
Unresolved issues remain marked DRAFT. The Verifier always follows this block,
including after a failed role or unavailable Manager response.

## Verification and saved runs

Every accepted run gets a new `research_data/<company>_<date>_<time>_<unique-id>/`
folder. It saves the filing texts, facts, role outputs, each node/tool input and
output under `nodes/`, `report.md`, `verified_report.md`, and verification marks.
Existing run directories and original reports are not overwritten.

The report's first line lists filings and accession numbers; its second line is
the run time. The verified report retains the filings line and puts its marks
table directly below that line. The original report contains hidden numerical
source annotations; normal Markdown rendering hides them. They are claims to
check, not trusted evidence. Visible numbers without annotations are also audited.

The Verifier receives only the compiled report, saved filing texts and saved facts.
It cannot read analyst outputs, the source registry, Manager reviews, `.env`, or
fetch replacement data. It skips only the marked Advisor thesis, not the deciding
number or other report parts. Filing identifiers, source-location metadata and
run timestamps are provenance, not analytical quantities.

Code first checks exact XBRL value/tag/start/end/unit/accession against saved
facts. Line checks allow presentation spacing, Unicode normalization and common
accounting negative formatting. Ratios are recomputed from their quoted inputs
with a restricted arithmetic grammar, Decimal arithmetic and explicit six-place
rounding. Each input is checked against saved facts or its filing line. A ratio
without a definition is unsupported. Saved user price is identified as user input,
not an SEC fact.

One verifier model call then checks whether the line actually states that number
for the claimed period, unit and definition, including competing filing definitions.
A model cannot override a failed code check. Marks are `correct`, `wrong`, or
`unsupported`. Corrections must pass the same source checks; ratio corrections
select an allowlisted formula and Python computes them. If saved evidence cannot
prove a correction, the verified text says unsupported instead of inventing one.
A model outage leaves claims unapproved and still produces an audit report. Semantic
interpretation depends on the model; passing checks is not a guarantee of accuracy.

An API rejection is not a parsing success or a completed analyst report. Each
model visit records its failure stage and redacted API status/code/message.
Returned provider responses are saved before JSON/schema validation, when a
response exists. A failed repair preserves earlier analyst content. `run_status.json`
and the CLI distinguish `passed`, `needs_review`, and `failed`; a report with no
analyst content or no auditable numbers fails. The earlier OpenAI runs failed
with exhausted paid-API credits; those previous runs are preserved. This project
now targets Purdue only and never retries against a paid service.

To verify a saved run, replace the path below with that run's actual folder:

```bash
.venv/bin/python equity_desk.py --verify-only "/absolute/path/to/research_data/SAVED_RUN_FOLDER"
```

To check a revised Markdown draft against the same saved evidence, add
`--report PATH_TO_REVISED_REPORT.md`. Verify-only copies that draft into a new
run folder, preserves the source run and performs all code and semantic checks.
It does not fetch SEC data or run the analysts or Manager. Semantic packets
retain the actual visible claim wording, including units beside each token;
that context is read from the report, not trusted from hidden annotations.

This uses a separate one-node `VerificationFlow`. It copies only the report,
saved filing texts and facts into another unique run folder. It runs no data
tools or analyst/Manager calls and leaves the source run unchanged.

## Validation

```bash
.venv/bin/python -m unittest -v test_equity_desk.py test_research_roles.py test_desk_verifier.py test_desk_flow.py test_live_failures.py test_purdue_api.py test_verifier_evidence.py test_verifier_batches.py test_quarterly_evidence.py test_period_binding.py test_fa_output_tokens.py
.venv/bin/python -m pip check
```

Tests use saved synthetic filings and stubbed SDK responses with the real CrewAI
Flow. They do not need a live SEC request or model call. The source/ratio tests,
call bounds, fixed order, correction safeguards, mandatory verification and
verify-only preservation are checked. Live model interpretation has not been
validated by the offline suite.

Design reference: Francis & Zhang (2026), https://doi.org/10.1016/j.frl.2026.110127.
The supplied role/graph requirements define this implementation; full Figure 1
access was unavailable. CrewAI is pinned to 1.15.34 because its Flow/memory API
was checked against that installed version.


## Purdue API connection check

```bash
.venv/bin/python check_purdue.py --list-only
.venv/bin/python check_purdue.py
```

The first command lists account models without generating text. The second lists
models and sends one short JSON request; neither starts the research Flow or a
COST report. Both save a key-free record under `provider_checks/`. A configured
model missing from the returned account list fails instead of selecting an
alternate provider.

Purdue uses `response_format.json_schema` for the configured vLLM model. The adapter
also supports the documented Ollama `format` field via `extra_body` if configuration
is explicitly changed to an available Ollama model/backend. Requests use
`max_tokens`: the Financial Analyst gets 16,384 tokens on both its initial and
repair calls; other roles keep the configured 8,192-token allowance, and the
short check uses 256. The selected allowance is included in the context budget
before any request is sent. Input, schema overhead, output allowance and the
2,048-token safety margin must fit the deployed model window. Over-budget
requests are blocked. Role limits and strict completion checks are unchanged;
`finish_reason=length` is rejected even if the returned JSON happens to parse.
Requests use `stream=false` and no remote tools. The final answer is read from
`choices[0].message.content`, not reasoning fields or `output_text`. Local JSON
Schema validation still enforces the same role contracts. Empty/null, truncated,
refused and tool-call responses fail closed without adding a hidden model call.

The first live short request succeeded with `gpt-oss:120b`: HTTP 200, reply
`{"ok": true}`, finish reason `stop`. Its record is in
`provider_checks/purdue_short_request_observed.json`. Only short connection tests and
model discovery were run during migration; the full COST report was not run.
Full-report context/output limits and model interpretation still require separate
live validation before a report can be claimed successful.

Official Purdue API documentation: https://docs.rcac.purdue.edu/services/genai/api/


## Deployed context limits and report recovery

Purdue's deployed `gpt-oss:120b` limit is 65,536 tokens, including input and output.
The previously saved HTTP 400 used 120,188 input tokens; changing JSON parsing or
raising `max_tokens` does not repair an oversized input. All model requests now
have a local token-budget check including schema tokens, the output allowance,
and a 2,048-token safety margin. Oversized requests stop before the API call;
there is no silent input truncation. The first local
count may download the public tokenizer vocabulary; no key or report is sent
with that vocabulary download. Cache it before running offline tests.

The Verifier still runs all independent code checks against the FULL saved texts
and original facts. Its semantic batches cover every eligible number ID exactly
once, with at most twelve claims per batch and recursive splitting if a batch
exceeds the context budget. An incomplete multi-claim response is rejected and
split into smaller batches, down to single claims, without repeating the same
packet. Failed parent attempts remain saved; only complete leaf responses count
toward final coverage. Each receives its report claims, original saved
facts, original line-numbered citation windows and relevant statement,
period/unit, competing-definition and correction context, and omits an uncited
quarterly filing from annual-only claims. An uncited quarter claim keeps quarterly
correction context. Releases and cited documents remain available. Repeated
report annotation prose and taxonomy text use lossless references. The original
report and facts are not rewritten; regression tests check exact round trips.
Every batch input, output, evidence-selection manifest and request budget is
saved in the new run. If one claim and its evidence still cannot fit, it is
recorded as a failed batch rather than truncated. Missing, duplicate or failed
semantic responses prevent completed verification. `code_status` is independent
of `semantic_status`; `semantic_completed` records whether all batch checks
finished, not whether every reported claim is correct.
Verify-only can reuse an earlier completed response only when its full packet
and instructions match exactly and its schema and claim coverage are valid.
The copied cache and batch output record that provenance. Code checks always run
again; changed facts, report claims or instructions prevent reuse.

Quote matching allows whitespace, line wrapping and equivalent hyphen glyphs.
It preserves numerical tokens, signs, units and other punctuation; a match alone
cannot establish period or definition. Accounting identifiers such as ASC 450-30
are excluded, including when report annotations split their digits. Nearby dollar
amounts and financial negative numbers remain eligible.

Purdue errors can use a `detail` field rather than `error.message`. Both are now
recorded, redacted, with the HTTP error body. A repair with empty sections or
no supported replacements cannot erase an earlier supported draft; the Manager still
checks the retained content and keeps any unresolved failures.

A transport repair does not repair a failed analyst report. Check the saved
Manager review and actual sections before using verify-only as a recovery step.
Verify-only audits numbers; it cannot regenerate missing research sections or
turn failed Manager findings into a complete equity-research report.

### Carry a reviewed Lab 07 worksheet

The existing desk command accepts `--worksheet-source SAVED_EVIDENCE_FOLDER`
and `--reviewed-worksheet REVIEWED_MARKDOWN` together. It copies only the
worksheet's declared filing texts, saved facts, method, price-reader inputs and
prior hook note into `inputs/lab07/`. The ticker must match. The Team → Worksheet
→ Final order is unchanged. The worksheet is carried byte for byte, including
its reviewed judgment, instead of regenerating it or using the generic
worksheet. This option does not treat historical Form 10 figures as current
quarterly facts.

The saved Lab 07 hook is now kept as `integrated_desk/lab07_hook.py`. It checks
visible numeric claims against the saved source lines, method, price data and
arithmetic. The desk hook also checks the immutable evidence and the exact
worksheet and final-report joins. This does not add a new semantic review of
previously reviewed prose. Filing references from the worksheet are merged
into the final report's first-line filing list. Offline replay retains this
worksheet and its evidence without reading the original external folder.

```bash
.venv/bin/python -B -m unittest -v test_reviewed_worksheet test_integrated_desk
```

### Screen a saved seeker registry

```bash
.venv/bin/python -u -B desk.py screen --registry PATH_TO_REGISTRY_JSON
```

With `--registry`, the Seeker node re-scores only saved inputs, using the saved
registry's as-of date, current factor settings, and a default lookback of the
configured window length. `--start-date` overrides that lookback. No SEC scan
or price refresh runs in this node. Original warnings and missing evidence
remain visible. `seeker/registry.json` is the unchanged snapshot;
`seeker/report.md` is the generated screen. Large groups are preserved in
`seeker/*.jsonl`; `screen.json` contains ranked rows plus group counts and file
references. Python selects the first ranked row and then runs the existing
Team → Worksheet → Final pipeline. Those later nodes keep their normal data
and model requirements. If there is no ranked ticker, they are not started;
the command prints `Spinoff parts: not applicable` and `Run status: empty_screen`.
Without `--registry`, `desk.py screen` looks for the latest saved registry in the
project. If it finds none, it stops and asks for `--registry PATH`. Research on
the selected ticker uses EDGAR or an available local packet.

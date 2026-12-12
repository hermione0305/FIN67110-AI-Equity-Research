# Team 7 product manual

The desk helps an absolute-return investor review an earnings release or screen for U.S. spin-offs. The final report includes the source accessions, verified research, and a worksheet. See the [repository README](../README.md#checkpoint-4-quick-start) for installation and commands.

## 1. Ready Check

| Date and time (ET) | Runner | Command evidenced | Fresh clone | Help needed | Outcome and run evidence |
| --- | --- | --- | --- | --- | --- |
| Run date pending. Confirmed Dec. 12, 2026. | Joseph Huntine | Exact command pending | Yes | None. Followed the README. | Joseph reported that the Desk ran successfully. The report link for this run is pending. |
| Dec. 6, 2026, 8:38:51 p.m. | Joseph Huntine | `check_purdue.py --list-only` | Unconfirmed | Unconfirmed | Passed. Purdue listed `gpt-oss:120b` as available. The check sent no generation request. [Model-list JSON](https://github.com/hermione0305/FIN67110-AI-Equity-Research/blob/a1c32e6d90642e1b3c1e1fe5201518d2675448c7/provider_checks/purdue_20261207T013853_6e65ab7c.json) |
| Dec. 6, 2026, 8:38:53 p.m. | Joseph Huntine | `check_purdue.py` | Unconfirmed | Unconfirmed | Passed. A short request to `gpt-oss:120b` returned `{"ok": true}`. [Short-request JSON](https://github.com/hermione0305/FIN67110-AI-Equity-Research/blob/a1c32e6d90642e1b3c1e1fe5201518d2675448c7/provider_checks/purdue_20261207T013855_1e2a36cd.json) |

The two December 6 JSON records cover the Purdue API checks. The fresh-clone run is documented separately in the first row.

## Desk workflow

The [quick start](../START-HERE.md) starts the browser Desk. **Run research** invokes the same pipeline as `desk.py TICKER`.

```mermaid
flowchart LR
  UI["Desk UI or one command"] --> SEC["SEC filings and release tools"]
  SEC --> SP["Spin-off seeker"]
  SEC --> R["Research Analyst"]
  SEC --> F["Financial Analyst and calculator"]
  R --> A["Investment Advisor"]
  F --> A
  A --> M["Strategy Manager"]
  R --> M
  F --> M
  M --> V["Verifier"]
  V --> W["Valuation worksheet"]
  SP --> W
  W --> C["Client view and final report"]
  V --> C
  C --> H["Source and output hook"]
```

The Advisor joins the Research and Financial Analysts' evidence. The worksheet joins the saved team evidence and the seeker results. Report assembly joins the checked research and worksheet, with the hook checking outputs along the pipeline.

### AI report chat

When a saved report is open in the UI, **AI report chat** answers questions from
that report. The user can ask follow-ups, and each answer displays exact excerpts
selected by line number from the saved report. If the report
does not provide a supporting excerpt, the answer is withheld as unsupported.
The assistant does not browse, change the report, or issue a Buy/Hold/Sell call.
Its prompt is in `report_chat.py`. The UI sends the question and report text
to Gemini or Purdue GenAI, using the selected provider's local `.env` key. Conversation
context is held in the browser page only and is not saved in the run folder.
This is an aid for navigating evidence, not an independent verification or
client approval step.

| Stage | What it does | Evidence to inspect |
| --- | --- | --- |
| SEC input | Selects filings from prepared local issuer data and reuses checksum-validated local documents. Missing SEC inputs stop the run. The optional market-price lookup can save a dated unadjusted closing-price receipt. | `sec_cache/index.json`, `team/selected_filings.json` |
| Seeker | Screens spin-offs within 90 calendar days after distribution. Missing evidence can leave a name unranked. | `seeker/screen.json`, `skill/seeker_output.txt` |
| Research Analyst | Uses filing text to explain the business and identify a driver with a cited Insight and a condition for reassessment. | `team/research_analyst.json` |
| Financial Analyst | Uses comparable reporting periods and Python-calculated ratios. | `team/facts.json`, `team/calculations.json` |
| Investment Advisor | Uses the analysts' outputs to explain a view and cite a deciding metric. | `team/investment_advisor.json` |
| Manager and Verifier | Check the five parts, require Insight lines, and check numbers against saved evidence. A failure keeps the run folder for review. | `team/review_final.json`, `team/run_status.json`, `team/verified_report.md` |
| Worksheet and hook | Read the saved team output and check the assembled report. Reviewed worksheet inputs include dated prices and liquidity evidence where available. | `team/worksheet_input.json`, `worksheet/worksheet.md`, `final_report.md` |

The worksheet is a pipeline step because the desk runs it after team verification, reads the saved verified team output, writes a separate worksheet result, then joins that result into the final report. The KR run stores the Seeker output, all team-stage evidence, and both worksheet files together: [skill output](../checkpoint_evidence/checkpoint4/kroger/skill/seeker_output.txt), [team run artifacts](../checkpoint_evidence/checkpoint4/kroger/team/), and [worksheet view](../checkpoint_evidence/checkpoint4/kroger/worksheet/worksheet.md). These saved outputs let a reviewer trace the diagram's stage transitions. KR ran from Shashank's patched clone, as described in the run record; it does not prove a fresh run on the current team snapshot.

## Decision threshold

Run a ticker in **Annual** mode to calculate the **Pro Forma** and **Market Comparables** scenarios. Comparable tickers are optional. For the market method, enter at least two comparable U.S. tickers so the desk can check their annual EPS and get unadjusted closes from the same trading session. The worksheet records the assumptions, filing accessions, and price sources it used.

**Pro Forma** projects five years of diluted EPS. It uses forecast EPS as a proxy for annual distributable earnings, discounts those five years, and adds the discounted terminal value based on year-five earnings with zero growth thereafter. **Market Comparables** uses one historical fiscal year of reported peer EPS to calculate trailing P/E. It applies the median and lowest peer multiples to the subject's year-two forecast EPS, then discounts the resulting prices to today.

The revenue forecast uses up to three annual growth observations and a comparable year-to-date observation when the saved filing supports it. It gives equal weight to the median company growth rate and the median annual growth rate of at least two selected peers with fiscal year ends within 183 days of the subject's. The prepared Kroger case uses the Census Bureau's January–October U.S. grocery-store sales growth for its industry benchmark and starts its earnings projection from Kroger's full-year adjusted EPS guidance.

Use the tabs at the top of **Decision threshold** to switch methods. The downside value sets that method's maximum purchase price. A reference price lets the panel check that price against the maximum. A user-entered reference price is a scenario input. If a run lacks the inputs for a method, the tab shows which evidence it needs.

## Spin-off screen sensitivity

[Candidate-level ranking comparison and reproduction command](../checkpoint_evidence/checkpoint4/MARKET_CAP_SENSITIVITY.md).

| Scenario | Market cap | Insider ownership | Equity incentives | Ranked names |
| --- | ---: | ---: | ---: | ---: |
| Baseline | 50 | 30 | 20 | 0 |
| Market-cap weight set to zero | 0 | 30 | 20 | 0 |

Both screens use the same saved registry, as of November 12, 2026, and the same August 14, 2026 start date. The registry contained 3,537 candidates. Two names reached factor scoring, and both lacked the necessary market-cap, insider ownership and incentive inputs. Removing market cap did not produce an eligible name. The other factor points stayed the same, with no verified nonzero retained points in this cohort. Ranking sensitivity will need a cohort with supported factor inputs. [Saved comparison](../checkpoint_evidence/checkpoint4/spinoff-sensitivity.json)

Shashank also checked a separate three-name snapshot as of November 22 using
evidence retrieved December 2. Vylor and MSG Rangers kept 20 equity-award points
each in both runs. Both remained unranked due to missing inputs. The later
retrieval date limits point-in-time interpretation. [Source review](https://github.com/shashankgopalakrishnan-dotcom/Equity-Analyst-Project/blob/2168930fe46ccb219dc1aa1fab7bbf0f9a5bdea3/WEEK_7/spinoff_review/UPDATED_SOURCE_REVIEW.md)
and [comparison](https://github.com/shashankgopalakrishnan-dotcom/Equity-Analyst-Project/blob/2168930fe46ccb219dc1aa1fab7bbf0f9a5bdea3/WEEK_7/spinoff_review/updated_comparison.json).

## Live publication and human audits

See the [live record](../LIVE_RECORD.md) for the release, EDGAR acceptance, original commit and timing of each documented publication. The [audit register](../AUDITS.md) contains both signed reviews. We selected KR to check quarter and year-to-date coverage and ADI to check how the report and worksheet handled the earnings release and valuation evidence.

| Measure | Result | Evidence |
| --- | --- | --- |
| Scorable pre-release calls | No eligible set established by the saved records | ADI is marked practice after the release. KR lacks a dated close and its saved view is not a released client rating. ADBE has a withheld client recommendation. |
| Hit rate | Unavailable | No established set of scorable calls. |
| Price-based base rate | Unavailable | No matched comparison set or return horizon established in the saved records. |

The recorded numbers and audits support conclusions about the cited cases. The available observation window does not establish investment performance or generalize to other issuers.

Read the [Client Decision Log](CLIENT_DECISION_LOG.md) for the team's decisions and reassessment conditions, [team judgment](TEAM_JUDGMENT.md) for what the team learned, and [team contributions](TEAM_CONTRIBUTIONS.md) for individual roles.

## Runs and limits

| Run | Evidence | Scope |
| --- | --- | --- |
| Alphabet and Microsoft | [Joseph's three-column comparison tables](../checkpoint_evidence/checkpoint4/GOOG_MSFT_Three_Column_Comparison.md) | Earlier offline replay with saved team inputs. Joseph used Windows. |
| Amazon (AMZN), Dec. 7 | [Live pipeline evidence](../checkpoint_evidence/checkpoint4/amzn-live/README.md) | EDGAR retrieval through final report completed in about 7 minutes 15 seconds. The final report contains the checked financial summary and worksheet. The investment recommendation remains withheld. |
| Analog Devices (ADI), Nov. 24 | [Week 6 live report](https://github.com/hermione0305/FIN67110-AI-Equity-Research/blob/a38efecb3853904368f79cc8d12e190d39c9c861/runs/live/ADI_2026-11-24_12-37-52_083862-0500_a5ba5da0f8/final_report.md) and [Shashank's signed audit](https://github.com/shashankgopalakrishnan-dotcom/Equity-Analyst-Project/blob/7528f0d29892d0b6f6404eac94290f2fc1923baf/WEEK_7/ADI_HUMAN_SOURCE_AUDIT.md) | Checkpoint 3 historical case. Shashank signed off on 36 material claims, with 0 errors and 4 missing or unsupported findings. The saved worksheet was written after EDGAR accepted the earnings filing, and the report was committed before the regular market close. The audit flags this timing for reconciliation with the course scoring rule. |
| Kroger (KR), Dec. 3 | [Original GitHub report](https://github.com/shashankgopalakrishnan-dotcom/Equity-Analyst-Project/blob/bc0680d230e03282f5be2c1f3d556e8ce7452bd4/WEEK_7/runs/live/KR_2026-12-03_10-33-46_460344-0500_fa2c4db9f6/final_report.md), [team copy](../checkpoint_evidence/checkpoint4/kroger/final_report.md), and [worksheet](../checkpoint_evidence/checkpoint4/kroger/worksheet/worksheet.md) | Passed 23/23 numeric checks on Shashank's patched clone. EDGAR accepted the 8-K at 7:04:21 a.m. ET. Shashank recorded the push to his branch at 10:45:25 a.m. ET, 3h 41m 4s after acceptance. The worksheet has no supported per-share value or dated receipt for the input price. |

Keep provider exports in the locally authorized data location. A clean clone requires the user's private credentials. A new analysis reads public filings and XBRL facts from EDGAR when a local SEC packet is unavailable. Keep the data date, source, and filing period visible. Results can still depend on source availability, model capacity and latency.

The two signed audits cover 36 ADI claims and 23 KR claims. The first KR publication was on Shashank's personal branch. The team package contains a copy of the KR report and links to its original publication. [Shashank's audit register](https://github.com/shashankgopalakrishnan-dotcom/Equity-Analyst-Project/blob/7528f0d29892d0b6f6404eac94290f2fc1923baf/WEEK_7/CHECKPOINT_4_AUDITS.md) and [updated submission manual](https://github.com/shashankgopalakrishnan-dotcom/Equity-Analyst-Project/blob/7528f0d29892d0b6f6404eac94290f2fc1923baf/WEEK_7/CHECKPOINT_4_PRODUCT_MANUAL_SUBMISSION.md).

### Local desk integration check

| Date (ET) | Runner | Environment | Setup help | Result |
| --- | --- | --- | --- | --- |
| Dec. 6, 2026 | Hermione Jiang | macOS, Python 3.12.4, existing virtual environment and Checkpoint 4 worktree | Codex supplied the test command | Both tests passed. Terminal reported `Ran 2 tests in 0.103s` and `OK`. |

From the Checkpoint 4 project root, Hermione ran:

```bash
CREWAI_STORAGE_DIR="$(mktemp -d)" \
CREWAI_DISABLE_TELEMETRY=true \
"$HOME/FIN67110/.venv/bin/python" -B -m unittest -v \
  test_integrated_desk.DeskTests.test_screen_order_local_inputs_one_folder_and_hook_every_output \
  test_integrated_desk.DeskTests.test_offline_replay_rebuilds_identical_report_without_any_network
```

The first test exercised the integrated stage order, report assembly, and output
checks with test inputs. The second rebuilt an identical fixture report offline.

## December 1 live-run attempts

Team member's status update for branch `checkpoint4-progress-20261201`. The
team member reported using Purdue GenAI's `gpt-oss:120b` with the evidence and
verification safeguards enabled.

| Ticker | Result |
| --- | --- |
| CPRT | Item 7 lookup failed on the first attempt. The team member reports a locally tested heading fix. The next attempt exceeded the Research Analyst's context budget. |
| VSTS | The Research Analyst's initial evidence packet exceeded the context budget. |
| CTRN | The initial Research Analyst request ran. The repair request exceeded the context budget, and the Verifier recorded 112 unresolved numeric claims. |

The team member reports 72 passing offline tests on that branch, including the
Item 7 regression, and a clean-clone CLI/UI help check using an existing
environment. The team member reported no qualifying final report
or worksheet published for these attempts. The stated CPRT and CTRN
24-hour cutoffs were December 2 at 6:30:40 a.m. and 7:00:06 a.m. ET,
respectively.

### Later attempts and handoff

Shashank's [earlier dated handoff](https://github.com/shashankgopalakrishnan-dotcom/Equity-Analyst-Project/blob/2168930fe46ccb219dc1aa1fab7bbf0f9a5bdea3/WEEK_7/RESTART_HERE_CHECKPOINT4.md) records the unresolved attempts before the successful Kroger run. It also records a late Marvell attempt, a Cracker Barrel
attempt that still needed review, and a new clean virtual-environment check
where a patched run received Purdue HTTP 500. See the [December 3 handoff](https://github.com/shashankgopalakrishnan-dotcom/Equity-Analyst-Project/blob/1466933f4fe44d1b8647e9f255976bc9900c0110/WEEK_7/RESTART_HERE_CHECKPOINT4.md) for the subsequent Kroger results.

The [revised product manual draft](https://github.com/shashankgopalakrishnan-dotcom/Equity-Analyst-Project/blob/2168930fe46ccb219dc1aa1fab7bbf0f9a5bdea3/WEEK_7/CHECKPOINT_4_PRODUCT_MANUAL_REVISED_DRAFT.md)
has the supporting tables. The team branch integrated Shashank's Item 7
heading fix and regression test in commit `9ce0fa7`. [Original Item 7 patch](https://github.com/shashankgopalakrishnan-dotcom/Equity-Analyst-Project/blob/2168930fe46ccb219dc1aa1fab7bbf0f9a5bdea3/WEEK_7/team_desk_item_heading_fix.patch).

Shashank's successful Kroger run used a patched clone based on `aa200e5` and
his local key. That patch overlaps the team's later filing parser and context
changes. Integration of the Kroger patch and an independent clean-clone run of
the team snapshot remain open. [Kroger patch review notes](https://github.com/shashankgopalakrishnan-dotcom/Equity-Analyst-Project/blob/1466933f4fe44d1b8647e9f255976bc9900c0110/WEEK_7/TEAM_DESK_KROGER_PATCH_NOTES.md).

## Final presentation

Use the [10-minute rehearsal and live pass gate](FINAL_PRESENTATION.md) to show
one client question from the filing through the worksheet and client decision.

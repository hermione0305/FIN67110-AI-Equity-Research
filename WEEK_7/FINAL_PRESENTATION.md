# Final presentation rehearsal

**Client question** · Does the latest filing support opening a position at the reference price?

Start the professor-assigned ticker, TOL, at 0:00. Keep the run open in the background and show the saved Kroger case while it runs. If the live run is still processing at 6:30, show its actual stage and return to the prepared evidence until the close. A pending run stays pending through the end of the presentation if necessary.

| Time | Speaker | Show and say |
| --- | --- | --- |
| 0:00–1:00 | Hermione | A client needs a traceable decision. The desk links claims to filings, checks periods and calculations, and identifies what evidence the client still needs. |
| 1:00–3:30 | Hermione | Trace Kroger's Q3 sales from Exhibit 99.1 line 181 to the two period columns, the Python calculation, and verifier marks N00001, N00002 and N00004. |
| 3:30–5:00 | Hermione | Stay with the prepared Kroger case. Enter illustrative base-case and downside values in the Decision threshold panel and show the evidence the client still needs. |
| 5:00–6:30 | Joseph | Name Purdue `gpt-oss:120b` on vLLM. Explain the limits of the saved-packet model comparison and the earlier Windows replay evidence. |
| 6:30–9:30 | Shashank | Return to the live TOL run. Show its filing and period, current run stage, Manager findings, Verifier status, and worksheet if available. Run the saved-output checks when the run finishes. |
| 9:30–10:00 | Hermione | State one thing the filing supports, one missing decision input, and what would change the view. |

## Innovation Quality · What would make this price actionable?

Open **Prepared KR case**. The case shows Kroger's verified sales growth and the
team's decision to defer opening a position. In **Decision threshold**, enter an
illustrative base-case value of **USD 90** and a downside value of **USD 65** per
share. The required margin is **27.8%**. The saved user-entered price of
**USD 66.94** is **25.6%** below the base-case value and **USD 1.94** above the
maximum purchase price. The panel shows that the scenario misses the criterion
and lists the missing dated close and per-share valuation.

**Speaker line.** “In this example, we would pay up to the downside value of
sixty-five dollars per share. The scenario price is higher. To use this rule
for a client decision, we need a dated close and evidence for both valuations.”

**TOL is the professor-assigned ticker.** Start it at 0:00, open the prepared KR
case while it runs, and use **Return to live run** at the demo checkpoint. Show
the actual filing and run status. If the run is still pending or finishes with
limitations, state the observed status and show any available evidence.

## Prepared case · Kroger

Show the `SALES` row of Exhibit 99.1 for the quarters ending Nov. 7, 2026 and Nov. 8, 2025. The values are USD 34,874 million and USD 33,859 million. Python computes `(34,874 / 33,859 − 1) × 100 = 2.997726%`. This establishes about 3.0% year-over-year sales growth for the comparable quarters. The saved run's code and semantic checks passed 23 of 23 numeric annotations. The human audit identified four disclosure gaps. [Saved filing and verification evidence](../checkpoint_evidence/checkpoint4/kroger/README.md) · [Human audit](KR_HUMAN_AUDIT_WORKSHEET.md)

Show that the worksheet lists USD 66.94 as user input without a dated closing-price receipt. It has no supported owner cash flow, per-share value, or release-versus-price view. The model's Hold came from the growth metric. The team's separately documented judgment was to defer opening a position until dated price and per-share value could be supported. [Saved worksheet](../checkpoint_evidence/checkpoint4/kroger/worksheet/worksheet.md) · [Team decision log](CLIENT_DECISION_LOG.md)

## Model and scope

The team configuration uses Purdue `gpt-oss:120b` on vLLM. In the team's limited saved-packet comparison, Gemma produced faster, cleaner Financial Analyst output. Qwen was slower and had more quote and prose issues. Both reached a context limit on the long Research Analyst request. This comparison covered specific role packets. It did not establish end-to-end superiority or a frontier-model benchmark. Joseph's earlier Windows replays establish that those saved-input cases could run on Windows. A fresh-clone live run uses different evidence. [Model configuration](../purdue_genai.json) · [Windows evidence](PRODUCT_MANUAL.md#1-ready-check)

The desk does not receive client holdings or risk limits. A portfolio-specific recommendation would require those inputs and separate review.

## Live pass gate

Run from the current team checkout with the local interpreter. The CLI reads its adjacent `.env` by default. Use `--env-file` for an existing private file and keep credentials uncommitted. Replace `TICKER` and `RUN_FOLDER` with the actual ticker and printed path.

```bash
.venv/bin/python -u -B desk.py TICKER --live-sec --env-file /path/to/private/.env
.venv/bin/python -B demo_review.py RUN_FOLDER
```

On Windows use `.venv/Scripts/python.exe`. Show the actual filing form, accession and period selected by live EDGAR. The latest 10-Q and the latest earnings exhibit can cover different periods. Use the comparables for the source you are displaying.

- Use `full_report_checks_passed` for the technical report gate. It requires `completed`, a saved report and worksheet, zero Manager findings, completed semantic verification and zero unresolved numeric claims.
- `completed_with_limitations` is an evidence-only result. Use the report to explain available SEC facts and the blockers. If the run is pending or failed, state its observed stage and status.
- Review `valuation_blockers` even if the report passed. For positive cash flow, identify whether the missing step is capitalization, the per-share calculation, or the price comparison. Use the recorded missing-input reasons. A comparative client view requires a dated reference close, supported per-share estimates and human review. A user-entered price alone is insufficient.
- Close with the evidence needed to change the decision. For example, name the relevant annual filing, matching capex or depreciation fact, dated share count, or closing-price receipt.

**Questions** · Shashank owns the live run and pass criteria. Hermione explains the analyst–verifier–worksheet join and Kroger caveats. Joseph explains the clean-clone and Windows evidence and the limits of saved-run comparisons. Everyone should be able to name the model and explain why a verified growth rate still leaves the price-based decision open.

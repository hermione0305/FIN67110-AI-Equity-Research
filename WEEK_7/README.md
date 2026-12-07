# Team 7 · Checkpoint 4

**Client:** An investor seeking absolute return.

## Current status

We integrated the research team, the verifier, and the valuation worksheet into one desk.
We tested the desk on Google and Microsoft and published an Analog Devices report last week.
On December 1, Shashank documented live-run attempts for CPRT, VSTS, and CTRN. None of those attempts produced a verified final report and worksheet. [Run notes](https://github.com/shashankgopalakrishnan-dotcom/Equity-Analyst-Project/blob/411d82e390f2a0efef1a9643c08e510bf87a1aa2/WEEK_7/CHECKPOINT_4_WORK_STATUS.md)


On December 3, the Kroger (KR) desk run passed automated verification with all 23 numeric checks correct. Shashank's publication record places the push 3h 41m 4s after EDGAR acceptance. [Original KR report on Shashank’s GitHub](https://github.com/shashankgopalakrishnan-dotcom/Equity-Analyst-Project/blob/bc0680d230e03282f5be2c1f3d556e8ce7452bd4/WEEK_7/runs/live/KR_2026-12-03_10-33-46_460344-0500_fa2c4db9f6/final_report.md). [Team copy of the final report](../checkpoint_evidence/checkpoint4/kroger/final_report.md) and [worksheet](../checkpoint_evidence/checkpoint4/kroger/worksheet/worksheet.md).

| Deliverable | Location |
| --- | --- |
| Setup and run instructions | [Repository README](../README.md#checkpoint-4-quick-start) |
| Product manual and evidence tables | [Product manual](PRODUCT_MANUAL.md) |
| Checkpoint 3 comparison tables | [GOOG and MSFT three-column comparisons](../checkpoint_evidence/checkpoint4/GOOG_MSFT_Three_Column_Comparison.md) |
| Market-cap sensitivity | [Ranking comparison and reproducible command](../checkpoint_evidence/checkpoint4/MARKET_CAP_SENSITIVITY.md) |
| Live pipeline artifacts | [AMZN run with skill, team, and worksheet outputs](../checkpoint_evidence/checkpoint4/amzn-live/README.md) |
| Client recommendation and decision log | [Client decision log](CLIENT_DECISION_LOG.md) |
| Individual contributions | [Team contributions](TEAM_CONTRIBUTIONS.md) |
| Team judgment | [Team judgment](TEAM_JUDGMENT.md) |
| Human audit worksheets and role diagnosis | [Signed Kroger audit](KR_HUMAN_AUDIT_WORKSHEET.md), [signed ADI audit](https://github.com/shashankgopalakrishnan-dotcom/Equity-Analyst-Project/blob/7528f0d29892d0b6f6404eac94290f2fc1923baf/WEEK_7/ADI_HUMAN_SOURCE_AUDIT.md), [Netflix 11-claim audit](../checkpoint_evidence/checkpoint4/CLAIM_AUDIT.md) |
| This week's earnings report | [Kroger live-run evidence and timestamps](../checkpoint_evidence/checkpoint4/kroger/README.md) |

For Brightspace, submit the repository tree permalink at the reviewed full commit SHA.

## Verification so far

The updated snapshot passed 238 desk unit and integration tests and 97 seeker
tests. The saved-report page backend loaded the prior ADI report from its
completed run folder. The tests include a fabricated growth result that is
four percentage points above the source-based result, an archive checksum
check, and a dated closing-price receipt test. A fresh semantic run for this
snapshot remains open. The imported Kroger report passed on the patched clone described in its evidence.

## Workshop demo

1. Enter a ticker in the local desk page. Use the instructor's ticker for the live run.
2. Show the SEC accession, a claim with its evidence, and the worksheet below the verified report. A saved report can illustrate these while a new run is in progress. Identify it as saved output.
3. Show the market-cap sensitivity table and explain which missing disclosures prevent the current cohort from ranking.
4. Show where a stage failure is saved. Explain the difference between missing evidence and a verified zero.

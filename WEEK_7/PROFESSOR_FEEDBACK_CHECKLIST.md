# Professor feedback checklist

Status updated Dec. 11, 2026, against the `final-project` branch and the saved Kroger (KR) case.

## Checkpoint 4 report feedback

- [x] Put the recommendation first in the prepared KR client view. `lab05_page.py` prepends `KR_CLIENT_RECOMMENDATION.md` before the detailed Desk report. The original saved `final_report.md` is retained unchanged as the desk-generated record.
- [x] State the deciding number in plain language: GAAP revenue grew about 3.0% from the comparable quarter a year earlier ($34.874 billion versus $33.859 billion).
- [x] Direct the reader to the detailed evidence: the opening page links to the earnings-release results, provisional assessment, and decision-threshold valuation sections.
- [x] Explain the two documents: the opening recommendation states the team decision and Desk status; the decision log records internal decisions, evidence, human review, and reconsideration conditions.
- [x] Keep team and Desk decisions distinct: the team decision is to defer a new position; the Desk rating is provisional Hold; the Desk's client recommendation status is withheld.
- [x] Correct the user-entered price in the log to $69.51/share. It is not a dated market close.

## Professor's presentation suggestion

- [x] Describe the differentiator as publicly reported insider holdings and transactions, not private insider information.
- [ ] Do not claim that insider-purchase inputs are available for the KR example: the saved worksheet marks them unavailable.
- [x] Add an in-app AI assistant/co-intelligence feature. The local `ask-the-desk` branch adds report-grounded Q&A to the Desk UI, with literal quote checks and a visible Google Gemini data-use notice.
- [ ] Run an end-to-end Gemini question on a saved report, check supported and unsupported questions, and save the resulting evidence. Until then, the feature is implemented but not yet demonstrated working.
- [ ] Push the assistant branch and save its GitHub permalink before presenting it as a working feature.
- [ ] Confirm a successful full Desk run using the pushed Gemini configuration. The provider and setup changes are committed, but the commits do not contain successful end-to-end run evidence.

## Evidence and scope

- The prepared KR view uses `WEEK_7/KR_CLIENT_RECOMMENDATION.md` as its opening page and then shows the saved report.
- The raw desk report and manifest remain unchanged so the saved run's integrity hashes remain valid.
- The written changes above reconcile the team decision with the Desk's withheld client status. They do not clear the Desk's open Manager review or establish a client-ready valuation.

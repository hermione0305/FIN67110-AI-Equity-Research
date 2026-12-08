# Kroger evidence reconciliation draft

This folder contains a period-correct working draft built from the saved Kroger 8-K earnings release and the saved 10-Q / CompanyFacts snapshot. It does not replace or alter the original run in `../kroger/`.

The original run is an automated pipeline artifact. This draft separates quarter, year-to-date, annual, and balance-sheet evidence so readers do not mistake a number from one period for another. It is not a new live desk run, and it does not change the original automated verification marks.

## Files

- [Reconciled worksheet](worksheet.md)
- [Revised client report draft](final_report.md)

## Sources

- [Kroger 2026-12-03 8-K filing index](https://www.sec.gov/Archives/edgar/data/56873/000110465926134087/0001104659-26-134087-index.html), accession `0001104659-26-134087`. The saved Exhibit 99.1 text is `../kroger/team/earnings_release_99_1.txt`.
- [Kroger 2026-09-18 10-Q filing index](https://www.sec.gov/Archives/edgar/data/56873/000110465926108926/0001104659-26-108926-index.html), accession `0001104659-26-108926`.
- [Kroger 2026 10-K filing index](https://www.sec.gov/Archives/edgar/data/56873/000110465926037723/0001104659-26-037723-index.html), accession `0001104659-26-037723`; fiscal year ended 2026-01-31.

## Scope and status

The quarter and year-to-date arithmetic below uses figures in the release's USD-millions tables. The annual facts use USD units from the saved SEC CompanyFacts response and the cited 10-K accession. Narrative claims with no reliable period binding have been removed or rewritten. A dated close receipt, reviewed Form 4 evidence, and an approved valuation assumption set are not present in the saved evidence, so those outputs remain unavailable. The team decision recorded elsewhere is to defer opening a new position; the old model-generated `Hold` is retained only as a historical model output.

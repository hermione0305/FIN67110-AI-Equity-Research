# TOL remediation status

Run reviewed: `runs/practice/TOL_2026-12-08_16-56-04_647346-0500_9d276fd14c`

## What changed

- Added a phone-contact exclusion to numeric claim extraction. The fresh report no longer treats the investor-relations telephone number as a financial claim.
- Added period binding for TOL's two-column FY fourth-quarter highlights and Q4 share-repurchase bullet. The separate full-year repurchase bullet remains distinct.
- Added ordered-year binding for parallel percentages. The 54% spec-home figure is FY2025 and 49% is FY2024.
- Added TOL-specific analyst instructions to distinguish reported results, forecasts, expected JV purchases, JV-owned sites and Toll-controlled sites, and to avoid unsupported causal explanations.
- Added the fiscal-year and denominator to the visible P/E label in the report compiler.

## Verification

- The fresh TOL desk run completed in 5m 7s using SEC EDGAR and the Purdue model. It selected the FY2026 Q4 8-K accepted on December 7, 2026 and saved the pre-acceptance December 7 unadjusted close.
- The Q4 highlights and table period mapping are supported by the release headings and table columns. The Q4 repurchase bullet is scoped under the Q4 heading; full-year repurchases remain separate.
- Targeted automated suite: 69 tests passed, including phone exclusion, the TOL Q4 highlights/repurchase bindings, paired FY2025/FY2024 spec-home percentages, and the visible annual-EPS P/E label.

## Still not approved

The fresh run remains `NEEDS_REVIEW`; `manager_clear=false`, `verifier_clear=false`, and the client view is withheld. The numeric verifier has 1 unresolved item (the live output was generated before the new visible P/E label fix). The Manager still flags inaccurate/missing 10-K quotations, unsupported forecast claims (including community/delivery ranges), unsupported land-site phrasing/periods, numeric prose, and a missing grounded Valuation Insights `Insight:`. Do not publish this run as approved.

The valuation worksheet has a dated reference close but no reviewed equity bridge, so per-share value and release view remain unavailable. Insider-purchase and median-dollar-volume evidence are also absent and should remain unavailable unless separately sourced and reviewed.

## Next action

Create a revised report from the saved run that removes unsupported claims and replaces defective quotes with exact excerpts from the cited SEC lines. Include a grounded valuation Insight using the supported home-sales gross-margin and operating-income changes, with no unproven cause. Rerun verify-only on that revised report, then rerun the full desk after the Manager prompt/citation issue is corrected. Keep this audit record and the original failed reports unchanged. Human review remains separate.

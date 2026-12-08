# Kroger (KR) — reconciled worksheet draft

**Status:** Evidence reconciliation draft; not a new pipeline run or a new verifier result. Original run artifacts remain unchanged in `../kroger/`.

## 1. Comparable fiscal quarter

The release labels its table as third quarter and year-to-date, with current and prior-year columns (Exhibit 99.1, lines 179–180). The quarter ended November 7, 2026 (line 19). Monetary values below are **USD millions**, as shown in the release table.

| Measure | Quarter ended 2026-11-07 | Comparable quarter ended 2025-11-08 | Calculation / source |
|---|---:|---:|---|
| Total revenue | $34,874m | $33,859m | Exhibit 99.1 line 181 |
| Operating profit (loss) | $996m | $(1,541)m | Line 190 |
| Net earnings attributable to Kroger | $662m | $(1,320)m | Lines 203, 205–209 |
| Diluted EPS | $1.11/share | $(2.02)/share | Line 217 |
| Average diluted shares | 591m | 655m | Line 219 |
| Operating margin | 2.856% | (4.551)% | Operating profit ÷ revenue; arithmetic below |
| Net margin attributable to Kroger | 1.898% | (3.898)% | Attributable net earnings ÷ revenue |

Calculations:

- Year-over-year revenue growth = `($34,874m / $33,859m − 1) × 100` = **2.9977%**, or **3.00%**. This is comparable-quarter growth, not quarter-over-quarter growth.
- Current-quarter operating margin = `$996m / $34,874m × 100` = **2.856%**.
- Prior-year-quarter operating margin = `−$1,541m / $33,859m × 100` = **−4.551%**. The large change needs context: do not describe it as a clean operating trend without assessing the prior-period items and release discussion.
- Current-quarter attributable net margin = `$662m / $34,874m × 100` = **1.898%**.
- Prior-year-quarter attributable net margin = `−$1,320m / $33,859m × 100` = **−3.898%**.

The release also reports merchandise costs of $26,846m vs. $25,957m (line 185), operating, general and administrative expense of $6,110m vs. $8,467m (line 186), rent of $200m vs. $194m (line 187), and depreciation and amortization of $722m vs. $782m (line 188). These are reported statement lines; this worksheet does not infer a causal explanation from them.

## 2. Year-to-date flows through November 7, 2026

These are **nine-month/year-to-date** flows from the 8-K release, not single-quarter results. The table heading is at lines 179–180; values below come from the same release accession `0001104659-26-134087`.

| Measure | YTD through 2026-11-07 | Comparable YTD through 2025-11-08 | Source |
|---|---:|---:|---|
| Revenue | $115,616m | $112,917m | Line 181 |
| Operating profit | $3,373m | $644m | Line 190 |
| Net earnings attributable to Kroger | $2,205m | $155m | Lines 203, 205–209 |
| Diluted EPS | $3.62/share | $0.23/share | Line 217 |
| Cash from operations | $4,063m | $4,658m | Cash flow table lines 299–300 and 326 |
| Payments for PP&E, including lease buyouts | $(3,468)m | $(2,909)m | Line 329 |
| Operating margin | 2.917% | 0.570% | Operating profit ÷ revenue |
| Free-cash-flow proxy | $595m | $1,749m | CFO less absolute PP&E payments incl. lease buyouts |

Calculations:

- YTD operating margin, current = `$3,373m / $115,616m × 100` = **2.917%**.
- YTD operating margin, prior = `$644m / $112,917m × 100` = **0.570%**.
- YTD cash-flow proxy, current = `$4,063m − $3,468m` = **$595m**.
- YTD cash-flow proxy, prior = `$4,658m − $2,909m` = **$1,749m**.

The release separately shows “Total capital investments, excluding lease buyouts” of $3,370m and $2,863m at line 356. Using that distinct definition would yield $693m and $1,795m. Do not mix it with the line 329 measure. This worksheet uses line 329 because it captures PP&E payments including lease buyouts.

## 3. Balance-sheet facts at the latest reported date

The 8-K balance sheet labels November 7, 2026 and November 8, 2025 (lines 247–248). These are **point-in-time** balances, not YTD flows.

| Measure | 2026-11-07 | 2025-11-08 | Source |
|---|---:|---:|---|
| Current portion of debt, including finance leases | $1,008m | $1,929m | Lines 270–271 |
| Noncurrent debt, including finance leases | $16,735m | $16,081m | Line 279 |
| Shareowners’ equity | $5,527m | $7,039m | Line 287 |
| Current assets | $13,396m | $15,994m | Line 258 |
| Current liabilities | $17,643m | $18,222m | Line 277 |
| Common shares outstanding | 583m | 642m | Line 291 |

Debt/equity, with reported debt including finance leases:

- 2026-11-07 = `($1,008m + $16,735m) / $5,527m` = **3.210x**.
- 2025-11-08 = `($1,929m + $16,081m) / $7,039m` = **2.558x**.

This is a balance-sheet ratio using the same release dates and the release’s equity definition. It includes finance leases. It is not the original 10-Q ratio, and it does not use the earlier August debt and equity values.

Current ratio at November 7 = `$13,396m / $17,643m` = **0.759x**. This is a simple reported balance-sheet ratio; assess the grocery business model and working-capital context before treating it as distress evidence.

## 4. Separate August 10-Q snapshot

The original `facts.json` values belong to the 10-Q for the period ended August 15, 2026 (accession `0001104659-26-108926`). They remain useful as a distinct earlier snapshot:

| Measure | Current 10-Q period | Comparable prior period | Correct label |
|---|---:|---:|---|
| Revenue | $80.742bn | $79.058bn | YTD, through 2026-08-15 / 2025-08-16 |
| Operating income | $2.378bn | $2.185bn | YTD, same periods |
| Net income | $1.543bn | $1.475bn | YTD, same periods |
| Diluted EPS | $2.51 | $2.20 | YTD, same periods |
| Operating cash flow | $3.085bn | $3.688bn | YTD, same periods |
| Equity | $5.840bn | $9.277bn | As of 2026-08-15 / 2025-08-16; definitions differ, so do not compare as a like-for-like equity series |
| Noncurrent debt | $13.915bn | Not selected | As of 2026-08-15 |
| Current debt | $1.452bn | Not selected | As of 2026-08-15 |

August YTD operating margin = `$2.378bn / $80.742bn × 100` = **2.945%**. The release’s later YTD margin through November 7 is **2.917%**. These use different period ends and must stay in separate rows.

The duplicate `revenue: unavailable`, `operating_income: unavailable`, and similar lines in the original worksheet reflect empty quarterly `current` slots in the 10-Q facts snapshot. They do not mean Kroger failed to report a quarter. The release-derived quarter facts are recorded separately in the saved quarterly facts file. This worksheet now presents those evidence lanes explicitly.

## 5. Annual owner-cash-flow inputs

The saved CompanyFacts data for 10-K accession `0001104659-26-037723`, fiscal year February 2, 2025 through January 31, 2026, provides:

| Input | Amount | XBRL tag / period |
|---|---:|---|
| Net income | $1.016bn | `us-gaap:NetIncomeLoss`, FY ended 2026-01-31 |
| Depreciation, depletion and amortization | $3.332bn | `us-gaap:DepreciationDepletionAndAmortization`, same FY |
| Payments to acquire productive assets | $3.855bn | `us-gaap:PaymentsToAcquireProductiveAssets`, same FY |
| Net cash from operating activities | $7.311bn | `us-gaap:NetCashProvidedByUsedInOperatingActivities`, same FY |

Calculations:

- Simplified owner-cash-flow proxy used by the worksheet = `net income + D&A − capex` = `$1.016bn + $3.332bn − $3.855bn` = **$0.493bn**.
- Reported cash-flow free-cash-flow measure = `CFO − capex` = `$7.311bn − $3.855bn` = **$3.456bn**.

These two measures differ because the first is a simplified proxy, while the second begins with reported operating cash flow. The $0.493bn proxy omits working-capital changes, net borrowing, dilution, noncontrolling interests, and other adjustments. Do not present it as a full valuation or forecast. The captured facts support the annual inputs; an analyst must still decide whether this proxy is suitable for the selected valuation method.

## 6. Outputs that remain unavailable

| Output | Status and reason |
|---|---|
| ROAE | **Unavailable.** The saved August and November equity balances are not a reviewed, definition-matched beginning/end pair for the quarter. The prior-year comparable balance is not beginning-of-period equity. No annualization. |
| P/E | **Unavailable.** The $66.94 value is user-entered without a dated close receipt. Quarter EPS is not annual or TTM EPS. The annual EPS or TTM numerator/denominator and dated market close must be matched before calculation. |
| Market close | **Unavailable.** No saved dated market-close receipt. $66.94 stays labeled user-entered price. |
| Per-share value / release view | **Unavailable.** Annual inputs are now identified, but there is no approved growth/discount assumption set, completed equity bridge, reviewed current preferred-share status, and dated market close in this saved case. Do not calculate or imply a supported target price. |
| Insider purchases | **Unavailable.** No reviewed Form 4 evidence set is saved. |
| Median daily dollar volume | **Unavailable.** No reviewed dated price-and-volume series is saved. |
| Current-quarter values from the August 10-Q | **Unavailable by design.** That 10-Q ends August 15; use the later release’s quarter values for the November 7 quarter. |

## 7. Decision status

The original model output `Hold` remains an agent-generated historical label. The recorded team/client decision is **defer opening a new position pending a dated reference price and a reviewed valuation**. That is the actionable status for this draft. The 3.00% year-over-year revenue growth is a deciding operating datapoint, not proof that the stock is attractive at $66.94.

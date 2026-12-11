# Netflix 11-claim audit worksheet

Use this table for the individual by-hand audit. The listed values are
prepared from the saved evidence and calculations. The reviewer must read
the original source and enter a result in each row.

**K** is the [Netflix FY2025 10-K](https://www.sec.gov/Archives/edgar/data/1065280/000106528026000034/nflx-20251231.htm), accession 0001065280-26-000034.
**E** is the [Q3 2026 Exhibit 99.1](https://www.sec.gov/Archives/edgar/data/1065280/000106528026000290/ex991_q326.htm), accession 0001065280-26-000290.
Line numbers refer to the saved plain-text extracts. Match the original
financial statement heading, period column, unit and figure.

| # | Claim | Expected value and period | Source | Human result |
| --- | --- | --- | --- | --- |
| 1 | Revenue | USD 45,183,036 thousand, FY2025 | K L693 | Pending |
| 2 | Operating income | USD 13,326,603 thousand, FY2025 | K L698 | Pending |
| 3 | Net income | USD 10,981,201 thousand, FY2025 | K L704 | Pending |
| 4 | Diluted EPS | USD 2.53/share, FY2025 | K L708 | Pending |
| 5 | Operating cash flow | USD 10,149,273 thousand, FY2025 | K L759 | Pending |
| 6 | Property and equipment purchases | USD 688,220 thousand outflow, FY2025 | K L761 | Pending |
| 7 | Short-term debt | USD 998,865 thousand, Dec. 31, 2025 | K L808 | Pending |
| 8 | Long-term debt | USD 13,463,971 thousand, Dec. 31, 2025 | K L811 | Pending |
| 9 | Stockholders' equity | USD 26,615,488 thousand, Dec. 31, 2025 | K L821 | Pending |
| 10 | Total revenue | USD 12,874,176 thousand, Q3 2026 | E L134 | Pending |
| 11 | GAAP diluted EPS | USD 0.87/share, Q3 2026 | E L148 | Pending |

Reviewer/date, correct count, error count and missing-evidence count are
pending human review. Count each row once.

## Failure diagnosis and verified repair scope

- Data extraction missed the year-end short-term-debt balance because the
  carrying amount was tagged `us-gaap:ShortTermBorrowings`. After the repair,
  the saved Company Facts now return USD 998,865,000 for the exact period and
  accession. The fixed Python calculation returns FY2025 debt/equity of
  0.543399×. The code does not substitute a forecast of next year's repayments.
- The Financial Analyst's review should compare Q3's reported-currency
  year-over-year revenue growth of 11.849111% with FY2025's 15.851069%
  reported-currency annual growth. Q3 grew 4.001958 percentage points more
  slowly. The two estimates have different reporting horizons.
- The Research Analyst and Advisor should distinguish management's explanation
  from an estimate. Exhibit 99.1 L36 records Q3 margin of 34.6% versus 28.2%
  and identifies expense timing and revenue upside as reasons for the beat
  relative to forecast. It does not isolate the timing impact in basis points.
  L39 identifies delayed ad capabilities as a factor in the revised revenue
  outlook. Its forecast revision is not a standalone dollar estimate of the
  rollout delay.
- The historical fallback lacked a closing price. With an eligible dated
  closing price and positive annual diluted EPS on the same share basis, the
  desk can compute P/E. The old fallback report stays a historical record.
- The offline growth test raises a fabricated growth calculation by four
  percentage points and checks that the verifier restores the source-based
  result even when the fabricated arithmetic agrees with its fabricated inputs.
  This is a regression test; it does not replace a fresh semantic run.

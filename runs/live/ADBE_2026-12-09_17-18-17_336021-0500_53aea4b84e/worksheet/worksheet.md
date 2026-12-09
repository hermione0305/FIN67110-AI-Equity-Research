## Worksheet

Reporting mode: quarterly. Quarter and year-to-date amounts are not annual amounts.

### Spinoff worksheet

not applicable

### Saved filing inputs

- after_tax_earnings: 1827000000 USD [source: team/facts.json; us-gaap:NetIncomeLoss; accession=0000796343-26-000156; start=2026-05-30; end=2026-08-28]
- user_price_USD_per_share: 208.1 USD/share [source: team/verification_facts.json; user input, not an SEC fact or market close]

### Python calculations


### Unavailable inputs

- capital_spending: unavailable — No exact saved USD fact for the selected reporting period.
- owner_cash_flow: unavailable — Annual owner cash flow and value cases are unavailable in quarterly mode or when the matched annual operands are missing. No annualization.
- insider_purchases: unavailable — Required reviewed inputs are not present in the saved team output.
- median_daily_dollar_volume: unavailable — Required reviewed inputs are not present in the saved team output.
- per_share_value: unavailable — Required reviewed inputs are not present in the saved team output.
- release_view: unavailable — Required reviewed inputs are not present in the saved team output.

Saved-input worksheet only. Missing separation, ownership and liquidity evidence is not estimated. Cash-flow capitalization is not equity value or a recommendation.

### Decision threshold valuations

Scenarios project one year of diluted EPS and hold the implied diluted share count constant.
The base repeats the latest annual sales growth and net margin. The downside caps growth at zero and uses the lower of the two annual net margins, with a floor of zero. Pro Forma divides projected EPS by the configured earnings yield. Market Comparables applies the median peer P/E to base EPS and the lowest peer P/E to downside EPS. Peer P/E uses annual reported earnings and a dated close.

#### Pro Forma

Requires matched annual revenue and net income for two years and current annual diluted EPS.

#### Market Comparables

Requires matched annual revenue and net income for two years and current annual diluted EPS.

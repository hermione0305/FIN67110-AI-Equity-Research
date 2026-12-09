"""Calculate decision scenarios from saved filing facts and market receipts."""
from datetime import date
from decimal import Decimal
from statistics import median
import re


def annual_fact(facts, concept, period, unit):
    if facts.get('mode', 'annual') != 'annual':
        return None
    dates = facts.get(f'{period}_period') or {}
    row = facts.get('concepts', {}).get(concept, {}).get(period)
    if not row or row.get('unit') != unit or row.get('form') not in ('10-K', '10-K/A'):
        return None
    if any(not row.get(key) or row[key] != dates.get(key) for key in ('start', 'end')):
        return None
    if not 300 <= (date.fromisoformat(row['end']) - date.fromisoformat(row['start'])).days + 1 <= 400:
        return None
    return row


def evidence(row):
    return {key: row.get(key) for key in ('val', 'tag', 'unit', 'start', 'end', 'accn', 'filed', 'filing_url')}


def estimate(base, downside, assumptions):
    if base <= 0 or downside < 0 or downside > base:
        return {'reason': 'The scenarios must produce a positive base value and a downside value from zero to the base value.'}
    return {'base': str(base), 'downside': str(downside), 'assumptions': assumptions}


def growth_observation(label, current, prior, **source):
    current, prior = Decimal(str(current)), Decimal(str(prior))
    if current <= 0 or prior <= 0:
        return None
    return {'label': label, 'growth': str(current / prior - 1),
            'current_sales': str(current), 'prior_sales': str(prior), **source}


def growth_forecast(history, industry, *, observed_downside=False):
    """Give newer company observations more weight before blending with industry."""
    ordered = sorted(history, key=lambda row: row['current_period'])
    history = [dict(row, weight=weight) for weight, row in enumerate(ordered, 1)]
    rates = [Decimal(row['growth']) for row in history]
    trend = sum(rate * row['weight'] for rate, row in zip(rates, history)) / sum(
        row['weight'] for row in history
    )
    benchmark = Decimal(industry['growth']) if industry else None
    base = (trend + benchmark) / 2 if benchmark is not None else trend
    downside = min(rates + ([benchmark] if benchmark is not None else []))
    if not observed_downside:
        downside = min(base, downside, Decimal(0))
    elif downside >= base:
        downside = base - Decimal('0.01')
    return {'base': str(base), 'downside': str(downside), 'company_trend': str(trend),
            'history': history, 'industry': industry, **({'observed_downside': True} if observed_downside else {})}


def annual_sales_growth(facts, label):
    current = annual_fact(facts, 'revenue', 'current', 'USD')
    prior = annual_fact(facts, 'revenue', 'prior', 'USD')
    if current and prior:
        return growth_observation(label, current['val'], prior['val'],
                                  current_period=current['end'], prior_period=prior['end'],
                                  accession=current['accn'])
    return None


def ytd_sales_growth(facts):
    revenue = facts.get('concepts', {}).get('revenue', {})
    current, prior = revenue.get('ytd_current'), revenue.get('ytd_prior')
    if current and prior and current['unit'] == prior['unit'] == 'USD':
        return growth_observation('Comparable year to date', current['val'], prior['val'],
                                  current_period=current['end'], prior_period=prior['end'],
                                  accession=current['accn'])
    return None


def earlier_annual_sales_growth(facts, raw):
    from equity_desk import fact_rows, pick_period
    prior = annual_fact(facts, 'revenue', 'prior', 'USD')
    if not prior:
        return []
    tag = prior['tag'].removeprefix('us-gaap:')
    rows = fact_rows(raw, tag, 'USD', True)
    history = []
    latest = prior
    for _ in range(2):
        eligible = [row for row in rows if 350 <= (
            date.fromisoformat(latest['end']) - date.fromisoformat(row['end'])
        ).days <= 380]
        periods = {(row['start'], row['end']) for row in eligible}
        if len(periods) != 1:
            break
        start, end = periods.pop()
        previous = pick_period(eligible, {'start': start, 'end': end, 'cik': facts['cik']}, True, tag, 'USD')
        if not previous:
            break
        observation = growth_observation('Earlier fiscal year', latest['val'], previous['val'],
                                         current_period=latest['end'], prior_period=previous['end'],
                                         accession=latest['accn'], prior_accession=previous['accn'])
        if observation:
            history.append(observation)
        latest = previous
    return history


def forecast_eps(first_year, growth, years):
    return [first_year * (1 + growth) ** offset for offset in range(years)]


def multi_year_value(first_eps, growth, rates, multiples, years, *, include_earnings):
    eps_paths = [forecast_eps(first, rate, years) for first, rate in zip(first_eps, growth)]
    assumptions = {'forecast_years': years}
    values = []
    for scenario, path, rate, multiple in zip(('base', 'downside'), eps_paths, rates, multiples):
        exit_value = path[-1] * multiple
        present_exit = exit_value / (1 + rate) ** years
        earnings_value = (sum(eps / (1 + rate) ** year for year, eps in enumerate(path, 1))
                          if include_earnings else Decimal(0))
        values.append(present_exit + earnings_value)
        assumptions.update({
            f'{scenario}_eps_path': [str(eps) for eps in path],
            f'{scenario}_eps': str(path[-1]),
            f'{scenario}_discount_rate': str(rate),
            f'{scenario}_exit_value': str(exit_value),
            f'{scenario}_present_exit': str(present_exit),
            f'{scenario}_present_earnings': str(earnings_value),
        })
    return values, assumptions


def capitalized_earnings(first_eps, growth, rates, rules, assumptions):
    base_rate, downside_rate = rates
    years = rules.get('pro_forma_years')
    if not years:
        return estimate(first_eps[0] / base_rate, first_eps[1] / downside_rate, assumptions)
    values, path = multi_year_value(first_eps, growth, rates, (1 / base_rate, 1 / downside_rate),
                                   years, include_earnings=True)
    return estimate(*values, {**assumptions, **path})


def guidance_pro_forma(low, high, rules, source, forecast):
    """Capitalize the midpoint and low end of a sourced annual EPS outlook."""
    base_yield = Decimal(rules['base_earnings_yield'])
    downside_yield = Decimal(rules['downside_earnings_yield'])
    if not 0 < low <= high or not 0 < base_yield <= downside_yield < 1:
        raise ValueError('Guidance and earnings yields must be positive and ordered.')
    midpoint = (low + high) / 2
    base_eps = midpoint * (1 + Decimal(forecast['base']))
    downside_eps = low * (1 + Decimal(forecast['downside']))
    return capitalized_earnings((base_eps, downside_eps), (Decimal(forecast['base']), Decimal(forecast['downside'])),
                                (base_yield, downside_yield), rules, {
        'base_eps': str(base_eps), 'downside_eps': str(downside_eps),
        'base_yield': str(base_yield), 'downside_yield': str(downside_yield),
        'guidance': {'low': str(low), 'high': str(high), **source},
        'growth_forecast': forecast,
    })


def kroger_guidance(release, filing):
    heading = re.search(r'(?m)^Full-Year (20\d{2}) Guidance\*$', release)
    if not heading or not filing.get('release_url'):
        return None
    lines = release[heading.end():].split('Free Cash Flow', 1)[0].splitlines()
    rows = [line for line in lines if line.startswith('EPS |')]
    ranges = re.findall(r'\$(\d+\.\d{2}) - \$(\d+\.\d{2})', rows[0]) if len(rows) == 1 else []
    if len(ranges) != 2:
        return None
    year = int(heading[1])
    low, high = map(Decimal, ranges[-1])
    return low, high, {'period': f'FY{year}', 'forecast_period': f'FY{year + 1}',
                       'accession': filing['accessionNumber'], 'url': filing['release_url']}


def kroger_release_ytd(release, filing, records):
    _, heading, statement = release.partition('CONSOLIDATED STATEMENTS OF OPERATIONS')
    rows = [line for line in statement.split('OPERATING EXPENSES', 1)[0].splitlines()
            if line.startswith('SALES |')]
    if not heading or len(rows) != 1 or 'YEAR-TO-DATE' not in statement.split(rows[0], 1)[0]:
        return None
    sales = re.findall(r'\$\s*\|\s*([\d,]+)', rows[0])
    current = records.get('quarter:subject:revenue:current', {}).get('period_end')
    prior = records.get('quarter:subject:revenue:prior', {}).get('period_end')
    if len(sales) != 4 or not current or not prior:
        return None
    return growth_observation('Comparable year to date',
                              *(int(value.replace(',', '')) * 1_000_000 for value in sales[2:]),
                              current_period=current, prior_period=prior, accession=filing['accessionNumber'])


def compute(facts, rules, peers, closes, *, ytd=None, earlier=(), guidance=None):
    inputs = {
        'current_revenue': annual_fact(facts, 'revenue', 'current', 'USD'),
        'prior_revenue': annual_fact(facts, 'revenue', 'prior', 'USD'),
        'current_net_income': annual_fact(facts, 'net_income', 'current', 'USD'),
        'prior_net_income': annual_fact(facts, 'net_income', 'prior', 'USD'),
        'current_eps': annual_fact(facts, 'diluted_eps', 'current', 'USD/shares'),
    }
    if not all(inputs.values()):
        unavailable = {'reason': 'Requires matched annual revenue and net income for two years and current annual diluted EPS.'}
        return {'pro_forma': unavailable, 'market_comparables': unavailable}

    revenue, previous_revenue, net, previous_net, eps = (
        Decimal(str(row['val'])) for row in inputs.values()
    )
    if min(revenue, previous_revenue, net, eps) <= 0:
        unavailable = {'reason': 'The earnings methods require positive annual revenue, current net income and current diluted EPS.'}
        return {'pro_forma': unavailable, 'market_comparables': unavailable}

    growth = revenue / previous_revenue - 1
    margin = net / revenue
    downside_growth = min(growth, Decimal(0))
    forecast = None
    if rules.get('growth_method') == 'annual_ytd_industry':
        annual = annual_sales_growth(facts, 'Latest fiscal year')
        history = ([annual] if annual else []) + list(earlier)
        if ytd and ytd['current_period'] > inputs['current_revenue']['end']:
            history.append(ytd)
        peer_growth = [row for ticker, peer in peers.items()
                       if (row := annual_sales_growth(peer.get('facts', {}), ticker))
                       and abs((date.fromisoformat(row['current_period']) -
                                date.fromisoformat(inputs['current_revenue']['end'])).days) <= 183]
        industry = {'label': 'Selected peers: median annual revenue growth',
                    'growth': str(median(Decimal(row['growth']) for row in peer_growth)),
                    'peers': peer_growth} if len(peer_growth) >= 2 else None
        if history:
            forecast = growth_forecast(history, industry, observed_downside=rules.get('observed_downside', False))
            growth, downside_growth = (Decimal(forecast[key]) for key in ('base', 'downside'))
    downside_margin = max(Decimal(0), min(margin, previous_net / previous_revenue))
    # Scale diluted EPS with projected net income, holding the implied
    # share count and the relationship between net income and EPS constant.
    base_eps = eps * (1 + growth)
    downside_eps = eps * (1 + downside_growth) * downside_margin / margin
    base_yield = Decimal(rules['base_earnings_yield'])
    downside_yield = Decimal(rules['downside_earnings_yield'])
    if not 0 < base_yield <= downside_yield < 1:
        raise ValueError('Decision valuation requires 0 < base earnings yield <= downside earnings yield < 1.')
    projection = {
        'base_growth': str(growth), 'downside_growth': str(downside_growth),
        'base_margin': str(margin), 'downside_margin': str(downside_margin),
        'base_eps': str(base_eps), 'downside_eps': str(downside_eps),
        'filing_inputs': {name: evidence(row) for name, row in inputs.items()},
    }
    if forecast:
        projection['growth_forecast'] = forecast
    first_eps = (base_eps, downside_eps)
    growth_rates = (growth, downside_growth)
    rates = (base_yield, downside_yield)
    pro_forma = capitalized_earnings(first_eps, growth_rates, rates, rules, {
        **projection, 'base_yield': str(base_yield), 'downside_yield': str(downside_yield),
    })
    if guidance and forecast:
        low, high, source = guidance
        pro_forma = guidance_pro_forma(low, high, rules, source, forecast)
        if 'assumptions' in pro_forma:
            pro_forma['assumptions'] = {**projection, **pro_forma['assumptions']}

    observations = {}
    for ticker, receipt in closes.items():
        row = annual_fact(peers.get(ticker, {}).get('facts', {}), 'diluted_eps', 'current', 'USD/shares')
        if not row or not row.get('filed') or receipt.get('ticker') != ticker:
            continue
        if receipt.get('adjusted') is not False or receipt.get('price_field') != 'Close' or not receipt.get('source_url'):
            continue
        day = receipt['trading_date']
        if row['filed'] >= day or not 0 <= (date.fromisoformat(day) - date.fromisoformat(row['end'])).days <= 400:
            continue
        peer_eps, close = Decimal(str(row['val'])), Decimal(receipt['close'])
        if peer_eps > 0 and close > 0:
            observations[ticker] = {'multiple': str(close / peer_eps), 'eps': evidence(row), 'close': receipt}

    # Compare only observations from the same regular trading session.
    days = {row['close']['trading_date'] for row in observations.values()}
    if len(observations) < 2 or len(days) != 1:
        market = {'reason': 'Requires at least two selected peers with positive annual diluted EPS and unadjusted closes from the same trading date.'}
    else:
        multiples = [Decimal(row['multiple']) for row in observations.values()]
        base_multiple, downside_multiple = median(multiples), min(multiples)
        market_assumptions = {
            **projection, 'base_multiple': str(base_multiple), 'downside_multiple': str(downside_multiple),
            'peers': observations,
        }
        years = rules.get('market_comparable_years')
        if years:
            values, path = multi_year_value(first_eps, growth_rates, rates, (base_multiple, downside_multiple),
                                            years, include_earnings=False)
            market = estimate(*values, {**market_assumptions, **path})
        else:
            market = estimate(base_eps * base_multiple, downside_eps * downside_multiple, market_assumptions)
    return {'pro_forma': pro_forma, 'market_comparables': market}


def render(methods):
    lines = ['### Decision threshold valuations', '',
             'Scenarios project one year of diluted EPS and hold the implied diluted share count constant.',
             'The base repeats the latest annual sales growth and net margin. The downside caps growth at zero and '
             'uses the lower of the two annual net margins, with a floor of zero. Pro Forma divides projected EPS '
             'by the configured earnings yield. Market Comparables applies the median peer P/E to base EPS and the '
             'lowest peer P/E to downside EPS. Peer P/E uses annual reported earnings and a dated close.']
    if any(row.get('assumptions', {}).get('forecast_years') for row in methods.values()):
        lines[2] = 'The scenarios compound their respective annual growth rates and hold the implied diluted share count constant.'
        lines[3] = ('The base uses the latest annual sales growth and net margin. The downside caps growth at zero '
                    'and uses the lower of the two annual net margins, with a floor of zero.')
    forecast = next((forecast for row in methods.values()
                     if (forecast := row.get('assumptions', {}).get('growth_forecast'))), None)
    if forecast:
        downside_method = ('The downside uses the lowest observed company or benchmark growth rate. '
                           'If it equals the base, the downside uses one percentage point less. '
                           if forecast.get('observed_downside') else 'The downside uses the lowest of zero and the observed rates. ')
        lines[3] = ('The base gives equal weight to the recency-weighted company growth rate and the industry benchmark '
                    'when a benchmark is available. ' + downside_method +
                    'The projection keeps the latest annual net margin in the base and uses the lower of the last '
                    'two margins, floored at zero, in the downside.')
    for key, name in (('pro_forma', 'Pro Forma'), ('market_comparables', 'Market Comparables')):
        row = methods[key]
        lines += ['', f'#### {name}', '']
        if 'reason' in row:
            lines.append(row['reason'])
            continue
        a = row['assumptions']
        years = a.get('forecast_years')
        if years:
            if key == 'pro_forma':
                lines.append(f'{years}-year earnings projection. Present value includes forecast EPS as a proxy '
                             'for annual distributable earnings plus a terminal value. Terminal value capitalizes the '
                             'final year EPS at the scenario earnings yield, with zero growth after the forecast.')
            else:
                lines.append(f'One completed fiscal year of reported peer EPS sets the trailing P/E. The model '
                             f'applies the median and lowest peer P/E to subject EPS in year {years} and discounts '
                             'the resulting price back to today.')
            lines += ['', '| Forecast year | Base diluted EPS (USD) | Downside diluted EPS (USD) |',
                      '| --- | ---: | ---: |']
            for year, (base, downside) in enumerate(zip(a['base_eps_path'], a['downside_eps_path']), 1):
                lines.append(f'| {year} | {Decimal(base):.2f} | {Decimal(downside):.2f} |')
            lines.append('')
        forecast = a.get('growth_forecast')
        if forecast:
            for observation in forecast['history']:
                weight = f", weight {observation['weight']}" if 'weight' in observation else ''
                lines.append(f"- {observation['label']} revenue growth: {Decimal(observation['growth']):.2%}, "
                             f"{observation['prior_period']} to {observation['current_period']} "
                             f"(SEC accession {observation['accession']}{weight}).")
            if forecast['industry']:
                industry = forecast['industry']
                lines.append(f"- {industry['label']}: {Decimal(industry['growth']):.2%}.")
                for observation in industry['peers']:
                    lines.append(f"  - {observation['label']}: {Decimal(observation['growth']):.2%}, "
                                 f"fiscal year ended {observation['current_period']} (SEC accession {observation['accession']}).")
            else:
                lines.append('- Industry adjustment unavailable. The projection uses the company observations.')
        lines.append(f"- Value per share: USD {Decimal(row['base']):,.2f} base, USD {Decimal(row['downside']):,.2f} downside.")
        for scenario in ('base', 'downside'):
            growth, margin, eps = (Decimal(a[f'{scenario}_{field}']) for field in ('growth', 'margin', 'eps'))
            pricing = (f"earnings yield {Decimal(a[f'{scenario}_yield']):.2%}" if key == 'pro_forma'
                       else f"peer P/E {Decimal(a[f'{scenario}_multiple']):.2f}x")
            if a.get('guidance'):
                lines.append(f'- {scenario.title()}: sales growth {growth:.2%}, projected adjusted diluted EPS USD {eps:.2f}, {pricing}.')
            else:
                lines.append(f'- {scenario.title()}: sales growth {growth:.2%}, net margin {margin:.2%}, projected diluted EPS USD {eps:.4f}, {pricing}.')
            if years:
                lines.append(f"- {scenario.title()} discount rate: {Decimal(a[f'{scenario}_discount_rate']):.2%}. "
                             f"Year {years} exit value: USD {Decimal(a[f'{scenario}_exit_value']):.2f}. "
                             f"Present value of exit: USD {Decimal(a[f'{scenario}_present_exit']):.2f}.")
                if key == 'pro_forma':
                    lines.append(f"- {scenario.title()} present value of forecast earnings: "
                                 f"USD {Decimal(a[f'{scenario}_present_earnings']):.2f}.")
        if 'guidance' in a:
            guide = a['guidance']
            lines.append(f"- {guide['forecast_period']} scales the midpoint and low end of {guide['period']} "
                         f"adjusted EPS guidance of USD {guide['low']} to {guide['high']} by the respective "
                         f"revenue growth rates. [SEC Exhibit 99.1]({guide['url']}).")
        for ticker, peer in a.get('peers', {}).items():
            close, eps = peer['close'], peer['eps']
            lines.append(f"- {ticker}: USD {close['close']} [close]({close['source_url']}) on {close['trading_date']} / "
                         f"annual diluted EPS USD {eps['val']} for {eps['end']} (accession {eps['accn']}) = {Decimal(peer['multiple']):.2f}x.")
        for name, source in a['filing_inputs'].items():
            lines.append(f"- {name}: {source['val']} {source['unit']}, {source['tag']}, {source['start']} to {source['end']}, accession {source['accn']}.")
    return lines

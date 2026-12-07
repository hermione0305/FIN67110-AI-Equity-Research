"""Render a limited report from checked SEC facts when the team draft needs review."""
import json
from pathlib import Path

from equity_desk import DATA, calculate, extract_facts, filing_urls
from quarterly_mode import extract_quarterly_facts
from .storage import canonical, digest


def render(root):
    root = Path(root)
    team = root / 'team'
    status = json.loads((team / 'run_status.json').read_text())
    if status['status'] not in ('needs_review', 'failed'):
        raise ValueError('An evidence-only report requires an unsuccessful team review.')

    facts = json.loads((team / 'facts.json').read_text())
    inputs = json.loads((root / 'inputs/desk_input.json').read_text())
    company = json.loads((team / 'company.json').read_text())
    if company['ticker'].upper() != (inputs.get('ticker') or root.name.split('_', 1)[0]):
        raise ValueError('The saved report inputs belong to a different ticker.')
    cik = int(company['cik'])
    cache = root / 'sec_cache'
    index = json.loads((cache / 'index.json').read_text())

    def checked_response(url):
        record = index[canonical(url)]
        file = (cache / record['file']).resolve()
        if not file.is_relative_to(cache.resolve()) or digest(file) != record['sha256']:
            raise ValueError('A saved SEC response failed its checksum check.')
        return file.read_bytes()

    raw = json.loads(checked_response(f'{DATA}/api/xbrl/companyfacts/CIK{cik:010d}.json'))
    saved_raw = json.loads((team / 'companyfacts_raw.json').read_text())
    if int(raw['cik']) != cik or int(facts['cik']) != cik or raw != saved_raw:
        raise ValueError('The worksheet and report must use the saved SEC Company Facts response.')
    selected_path = team / 'selected_filings.json'
    selected = json.loads(selected_path.read_text()) if selected_path.exists() else {}
    quarterly = None
    if '10-Q' in selected:
        statement = selected['10-Q']
        base, _ = filing_urls(cik, statement)
        if statement['primary_url'] != base + statement['primaryDocument']:
            raise ValueError('The saved quarterly document does not belong to its selected accession.')
        quarterly = extract_quarterly_facts(raw, facts['cik'], statement, checked_response(statement['primary_url']))
    primary = quarterly if facts.get('mode') == 'quarterly' else extract_facts(raw, facts['cik'])
    if primary != facts:
        raise ValueError('Saved report figures differ from the source-backed SEC extraction.')

    lines = [f"# {company['ticker']} — SEC financial summary", '',
             '**Completed with limitations.** The analyst draft requires review. '
             'The figures below were checked against the saved SEC XBRL response.', '',
             '| Metric | Reporting window | Value | Unit | Start | End | SEC accession | XBRL tag |',
             '| --- | --- | ---: | --- | --- | --- | --- | --- |']
    windows = {'current': 'Current', 'prior': 'Prior-year comparison',
               'ytd_current': 'Current year to date', 'ytd_prior': 'Prior year to date'}
    groups = [primary, quarterly] if quarterly and primary is not quarterly else [primary]
    if not any(group['concepts']['revenue'].get('current') for group in groups):
        raise ValueError('A limited financial report requires sourced revenue for the current period.')
    for group in groups:
        for name, concept in group['concepts'].items():
            for window in group.get('period_keys', ('current', 'prior')):
                row = concept.get(window)
                if row is None:
                    continue
                period = f"{windows[window]} ({group.get('mode', 'annual')})"
                lines.append(f"| {name.replace('_',' ').capitalize()} | {period} | {row['val']:,} | {row['unit']} | "
                             f"{row.get('start') or '—'} | {row['end']} | {row['accn']} | {row['tag']} |")
    lines += ['', '## Calculations from the figures above', '']
    for group in groups:
        calculations = calculate(group)
        label = group.get('mode', 'annual').capitalize()
        for name, key in (('year-over-year revenue growth', 'revenue_growth_pct'),
                          ('operating margin', 'operating_margin_pct')):
            detail = calculations[key]
            suffix = ' percent' if detail['value'] is not None else ''
            lines.append(f"- {label} {name} — {detail['arithmetic']}{suffix}")

    lines += ['', '## Review still required', '',
              'Investment thesis and rating withheld. Missing metrics remain unavailable. '
              'See `team/verified_report.md` and `team/run_status.json` for the original review.', '']
    return '\n'.join(lines)

"""Render a limited report from checked SEC facts when the team draft needs review."""
import json
from pathlib import Path
import re
from types import SimpleNamespace

from equity_desk import DATA, calculate, document_text, extract_facts, filing_urls, index_details, release_lines
from period_binding import PeriodResolver, TOKEN
from quarterly_evidence import QUARTER_IDS, quarter_records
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

    release_lines_for_report = []
    release_records = {}
    earnings = selected.get('8-K', {})
    if inputs.get('include_checked_release') and earnings.get('release_url'):
        base, index_url = filing_urls(cik, earnings)
        release_url = earnings['release_url']
        if release_url.startswith(base) and canonical(index_url) in index and canonical(release_url) in index:
            _, documents = index_details(checked_response(index_url), index_url)
            if any(doc['url']==release_url and re.fullmatch(r'EX-99\.0?1',doc['type'],re.I) for doc in documents):
                release = document_text(SimpleNamespace(content=checked_response(release_url)))
                currency = (primary['concepts']['revenue'].get('current') or {}).get('unit')
                release_records = quarter_records(release, release_lines(release), earnings['accessionNumber'], currency)
                release_lines_for_report = release_summary(release_records, release_url)
                if inputs.get('include_dated_release_highlights'):
                    release_lines_for_report.extend(dated_business_highlights(release, release_url))
    source_description = ('The figures below were checked against the saved SEC exhibit and XBRL response.'
                          if release_lines_for_report else
                          'The figures below were checked against the saved SEC XBRL response.')
    lines = [f"# {company['ticker']} — SEC financial summary", '',
             f'**Completed with limitations.** The analyst draft requires review. {source_description}', '',
             *release_lines_for_report]
    lines += ['| Metric | Reporting window | Value | Unit | Start | End | SEC accession | XBRL tag |',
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

    if inputs.get('include_revenue_period_comparison'):
        lines.extend(revenue_period_comparison(release_records, earnings.get('release_url'), quarterly))

    if inputs.get('show_provisional_report'):
        lines.extend(provisional_section(team, status, release_records,
                                         omit_unresolved=inputs.get('omit_unresolved_placeholders', False)))
    else:
        lines += ['', '## Review still required', '',
                  'Investment thesis and rating withheld. Missing metrics remain unavailable. '
                  'See `team/verified_report.md` and `team/run_status.json` for the original review.', '']
    return '\n'.join(lines)


def dated_business_highlights(release, release_url):
    document = 'earnings_release_99_1'
    resolver = PeriodResolver({document:release})
    entries = []
    for line, text in enumerate(resolver.lines[document], 1):
        tokens = [token for token in TOKEN.finditer(text)
                  if token[0].startswith('$') or token[0].endswith('%')]
        bindings = [resolver.release_business_highlight(document, line, token) for token in tokens]
        if bindings and all(bindings):
            end = bindings[0]['period_end']
            entries.append(f'- {text.strip().lstrip("• ")} [Exhibit line {line}, quarter ended {end}]({release_url})')
    return ['', '## Earnings release business highlights', '', *entries, ''] if entries else []


def provisional_section(team, status, release_records, *, omit_unresolved=False):
    advisor_file = team / 'investment_advisor.json'
    advisor = json.loads(advisor_file.read_text(encoding='utf-8')) if advisor_file.exists() else {}
    rating, thesis = advisor.get('recommendation'), advisor.get('thesis')
    lines = ['', '## Provisional investment assessment', '',
             'The advisor assessment still has open review findings. Use the checked SEC figures above for filing facts.', '']
    if rating in ('Buy', 'Hold', 'Sell') and isinstance(thesis, str) and thesis.strip():
        lines.extend([f'**Provisional rating: {rating}**', '', thesis.strip().replace('<!--', '&lt;!--'), ''])
    else:
        lines.extend(['Advisor thesis or rating unavailable. The advisor did not produce a complete assessment.', ''])
    report_path = team / 'verified_report.md'
    if report_path.exists():
        report = report_path.read_text(encoding='utf-8')
        _, heading, body = report.partition('\n# Equity Research Report\n')
        if heading:
            draft = body.partition('\n## Investment Recommendation\n')[0].strip()
            lines.extend(['## Analyst report draft', ''])
            if omit_unresolved:
                paragraphs = re.split(r'\n[ \t]*\n', draft)
                readable = [paragraph for paragraph in paragraphs
                            if '[unsupported: no provable correction]' not in paragraph]
                draft = '\n\n'.join(readable)
                if len(readable) != len(paragraphs):
                    lines.extend(['Draft passages with unresolved figures are listed in `team/verified_report.md`.', ''])
            lines.extend([draft, ''])
    unresolved = status.get('unresolved_numbers')
    if unresolved is not None:
        lines.append(f'- Numeric review: {unresolved} of {status.get("number_count", 0)} claims unresolved.')
    if status.get('advisor', {}).get('manager_clear') is False:
        lines.append('- Manager review: findings remain open.')
    missing = [label for key, label in zip(QUARTER_IDS, (
        'quarterly revenue', 'prior-year quarterly revenue', 'quarterly diluted EPS', 'quarterly revenue growth'
    )) if release_records.get(key, {}).get('value') is None]
    if missing:
        lines.append('- Unavailable from the checked earnings exhibit: ' + ', '.join(missing) + '.')
    lines.extend(['- The worksheet below lists unavailable valuation and research inputs.', ''])
    return lines


def release_summary(records, release_url):
    current, prior, eps, growth = (records[key] for key in QUARTER_IDS)
    if current['value'] is None:
        return []
    lines = ['## Earnings release — reported quarter', '',
             f"[SEC Exhibit 99.1]({release_url}) · {current['filing']}", '',
             '| Metric | Duration | Period end | Value | Unit | Saved release line |',
             '| --- | --- | --- | ---: | --- | ---: |']
    for label, record in (('Total revenue', current), ('Prior-year total revenue', prior), ('Diluted EPS', eps)):
        if record['value'] is not None:
            lines.append(f"| {label} | {record['duration']} | {record['period_end']} | {record['value']} | "
                         f"{record['unit']} | {record['line']} |")
    if growth['value'] is not None:
        lines += ['', f"- Year-over-year revenue growth — {growth['arithmetic']} percent"]
    if eps['value'] is None:
        lines += ['', 'Diluted EPS could not be established from the release table.']
    return [*lines, '', '## Historical SEC XBRL figures', '']


def revenue_period_comparison(release, release_url, quarterly):
    if not release or not quarterly:
        return []
    recent, recent_prior, _, growth = (release[key] for key in QUARTER_IDS)
    history = quarterly['concepts']['revenue']
    earlier, earlier_prior = history.get('current'), history.get('prior')
    if not earlier or not earlier_prior or growth.get('value') is None:
        return []
    if (not recent.get('period_end') or not recent_prior.get('period_end')
            or recent['period_end'] <= earlier['end'] or recent_prior['period_end'] <= earlier_prior['end']
            or recent.get('unit') != recent_prior.get('unit')
            or earlier['unit'] != earlier_prior['unit']
            or recent['unit'].split()[0] != earlier['unit']):
        return []
    historical_growth = calculate(quarterly)['revenue_growth_pct']['value']
    if historical_growth is None:
        return []

    return [
        '', '## Revenue growth across reporting periods', '',
        '| Source | Quarter end | Comparable prior-year quarter end | Revenue growth YoY |',
        '| --- | --- | --- | ---: |',
        f"| [Latest SEC earnings release]({release_url}), line {recent['line']} | "
        f"{recent['period_end']} | {recent_prior['period_end']} | {float(growth['value']):+.2f}% |",
        f"| Earlier Form 10-Q, accession {earlier['accn']} | "
        f"{earlier['end']} | {earlier_prior['end']} | {historical_growth:+.2f}% |",
        '', 'Each row compares its own quarter with the corresponding prior-year quarter. '
        'The two rows describe different reporting periods.', '',
    ]

"""Inspect saved Desk evidence for a presentation without any model or network calls."""

import argparse
from datetime import date
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path

from research_roles import PARTS


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (FileNotFoundError, ValueError):
        return default


def has_dated_close(run, ticker, reference_price):
    close = read_json(run / 'inputs/closing_price.json', {})
    if not ticker or close.get('ticker') != ticker or not close.get('source_url'):
        return False
    try:
        date.fromisoformat(close['trading_date'])
        price = Decimal(close['close'])
        return price.is_finite() and price > 0 and price == Decimal(str(reference_price))
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return False


def inspect_run(run):
    team = run / 'team'
    status = read_json(run / 'status.json', {})
    review = read_json(team / 'review_final.json', {})
    verification = read_json(team / 'run_status.json', {})
    code_checks = read_json(team / 'verification_code_checks.json', {})
    marks = read_json(team / 'verification_marks.json', [])
    worksheet = read_json(run / 'worksheet/worksheet.json', {})
    calculations = worksheet.get('calculations', {})
    unavailable = worksheet.get('unavailable', {})
    company = read_json(team / 'company.json', {})
    filings = read_json(team / 'selected_filings.json', {})
    timings = read_json(run / 'timings.json', {})

    count = verification.get('number_count', 0)
    mark_ids = {mark.get('id') for mark in marks}
    manager_clear = set(review) == set(PARTS) and all(review[part] == [] for part in PARTS)
    verifier_clear = (
        verification.get('status') == 'passed'
        and verification.get('semantic_completed') is True
        and verification.get('unresolved_numbers') == 0
        and type(count) is int and count > 0
        and count == len(marks) == len(mark_ids)
        and mark_ids == set(code_checks)
        and all(mark.get('mark') == 'correct' for mark in marks)
        and all(check and check[0] == 'correct' for check in code_checks.values())
    )
    worksheet_saved = bool(worksheet) and (run / 'worksheet/worksheet.md').is_file()
    checked_report = (
        status.get('status') == 'completed'
        and manager_clear and verifier_clear and worksheet_saved
        and (run / 'final_report.md').is_file()
    )

    valuation_blockers = {}
    reference_price = worksheet.get('inputs', {}).get('user_price_USD_per_share')
    if not has_dated_close(run, company.get('ticker'), reference_price):
        valuation_blockers['reference_close'] = 'Supply a dated close receipt that matches this issuer and worksheet price.'
    if not worksheet_saved:
        valuation_blockers['worksheet'] = 'No completed worksheet was saved.'
    else:
        for name in ('after_tax_earnings', 'capital_spending', 'depreciation',
                     'owner_cash_flow', 'value_cases', 'per_share_value', 'release_view'):
            if name in unavailable:
                valuation_blockers[name] = unavailable[name]
        if not calculations.get('owner_cash_flow') and 'owner_cash_flow' not in unavailable:
            if Decimal(worksheet.get('inputs', {}).get('capital_spending', '0')) < 0:
                valuation_blockers['owner_cash_flow'] = 'Saved capex is negative. Check the source sign convention.'
        if worksheet.get('kind') == 'reviewed_lab07':
            valuation_blockers['reviewed_worksheet'] = 'Check the reviewed worksheet and its dated evidence manually.'
        elif not any(name.endswith('_per_share') for name in calculations):
            valuation_blockers.setdefault('per_share_value', 'No per-share value calculation was saved.')

    return {
        'run_status': status.get('status', 'unavailable'),
        'failed_stage': status.get('part'),
        'recorded_error': status.get('error'),
        'last_timed_stage': next(reversed(timings), None),
        'selected_filings': {
            form: {'accession': row.get('accessionNumber'), 'report_date': row.get('reportDate')}
            for form, row in filings.items()
        },
        'manager_clear': manager_clear,
        'verifier_clear': verifier_clear,
        'semantic_completed': verification.get('semantic_completed', False),
        'unresolved_numbers': verification.get('unresolved_numbers'),
        'number_count': count,
        'worksheet_saved': worksheet_saved,
        'full_report_checks_passed': checked_report,
        'research_report_status': status.get('research_report_status', 'unavailable'),
        'client_recommendation_status': status.get('client_recommendation_status', 'withheld'),
        'client_recommendation_reason': status.get('client_recommendation_reason'),
        'client_view_reason': status.get('client_view_reason'),
        'valuation_blockers': valuation_blockers,
        'client_view': 'withheld' if valuation_blockers or not checked_report else 'requires_human_review',
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path, help='Saved Desk run or prepared evidence directory')
    run = parser.parse_args().run
    if not run.is_dir():
        parser.error('Run directory does not exist.')
    print(json.dumps(inspect_run(run), indent=2))


if __name__ == '__main__':
    main()

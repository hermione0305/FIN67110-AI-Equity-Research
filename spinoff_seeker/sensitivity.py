"""Compare a saved spin-off screen with its market-cap weight set to zero."""

import argparse
from collections import Counter
from copy import deepcopy
from datetime import date, timedelta
import json
from pathlib import Path

from integrated_desk.storage import digest, iter_names
from .audit import compare_scores
from .seeker import default_factors, screen


def compare(registry, start=None, config=None):
    metadata = {}
    candidates = 0
    # Complete the stream before using its
    # metadata and keep only rows that could belong to a ranking cohort.
    potential = []
    for row in iter_names(registry, metadata):
        candidates += 1
        facts = row.get('facts', {})
        if row.get('trading_evidence') and all(
            (facts.get(field) or {}).get('value')
            for field in ('distribution_date', 'record_date')
        ):
            potential.append(row)
    asof = date.fromisoformat(metadata['asof'])
    baseline_config = config if config is not None else default_factors()
    start = start or (asof - timedelta(days=baseline_config['window_days']))
    changed_config = deepcopy(baseline_config)
    changed_config['factors']['market_cap']['weight'] = 0

    results = [screen(potential, start, asof, rules)
               for rules in (baseline_config, changed_config)]
    baseline, no_cap = [
        {row['cik']: (number, row) for number, row in enumerate(result['ranked'], 1)}
        for result in results
    ]
    checks = compare_scores(*results, 'market_cap')
    if not checks['passed']:
        raise ValueError('Factor invariance check failed: ' + '; '.join(checks['failures']))
    rows = []
    for cik in dict.fromkeys([*baseline, *no_cap]):
        before, before_row = baseline.get(cik, (None, {}))
        after, after_row = no_cap.get(cik, (None, {}))
        candidate = after_row or before_row
        rows.append({'cik': cik, 'ticker': (candidate['facts'].get('ticker') or {}).get('value'),
                     'baseline_rank': before, 'zero_cap_rank': after,
                     'baseline_points': before_row.get('total_points'),
                     'zero_cap_points': after_row.get('total_points')})
    gaps = Counter(reason for row in results[0]['unranked'] if 'scores' in row
                   for reason in row.get('reasons', []))
    return {'as_of': asof.isoformat(), 'start': start.isoformat(),
            'registry_sha256': digest(registry), 'registry_candidates': candidates,
            'before_weights': {key: item['weight'] for key, item in baseline_config['factors'].items()},
            'after_weights': {key: item['weight'] for key, item in changed_config['factors'].items()},
            'baseline_ranked': len(baseline), 'zero_cap_ranked': len(no_cap),
            'score_checks': checks, 'baseline_cohort_gaps': dict(gaps),
            'rows': rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('registry', type=Path)
    parser.add_argument('--start-date', type=date.fromisoformat)
    parser.add_argument('--factors', type=Path)
    args = parser.parse_args()
    config = json.loads(args.factors.read_text(encoding='utf-8')) if args.factors else None
    print(json.dumps(compare(args.registry, args.start_date, config), indent=2))


if __name__ == '__main__':
    main()

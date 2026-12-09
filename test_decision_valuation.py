import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from integrated_desk.storage import digest, put
from integrated_desk.valuation import compute
from integrated_desk import worksheet
from lab05_page import Jobs, prepared_case


def annual_facts():
    current = {'start': '2025-01-01', 'end': '2025-12-31'}
    prior = {'start': '2024-01-01', 'end': '2024-12-31'}
    concepts = {}
    for name, values, unit in (
        ('revenue', (1100, 1000), 'USD'),
        ('net_income', (110, 80), 'USD'),
        ('diluted_eps', (5, 4), 'USD/shares'),
    ):
        concepts[name] = {
            period: {**dates, 'val': value, 'form': '10-K', 'unit': unit, 'filed': '2026-02-15',
                     'tag': name, 'accn': '0000000001-26-000001'}
            for period, dates, value in zip(('current', 'prior'), (current, prior), values)
        }
    return {'current_period': current, 'prior_period': prior, 'concepts': concepts}


class DecisionValuationTests(unittest.TestCase):
    def setUp(self):
        self.rules = {'base_earnings_yield': '0.10', 'downside_earnings_yield': '0.12'}
        self.facts = annual_facts()
        self.peers = {symbol: {'facts': annual_facts()} for symbol in ('AAA', 'BBB')}
        self.closes = {
            symbol: {'ticker': symbol, 'close': close, 'trading_date': '2026-03-02',
                     'adjusted': False, 'price_field': 'Close', 'source_url': 'https://example.com'}
            for symbol, close in (('AAA', '50'), ('BBB', '70'))
        }

    def test_reproducible_base_and_downside_for_each_method(self):
        methods = compute(self.facts, self.rules, self.peers, self.closes)
        pro_forma = methods['pro_forma']
        comparable = methods['market_comparables']
        self.assertEqual(Decimal(pro_forma['base']), Decimal('55'))
        self.assertEqual(Decimal(pro_forma['downside']), Decimal(4) / Decimal('.12'))
        self.assertEqual(Decimal(comparable['base']), Decimal('66'))
        self.assertEqual(Decimal(comparable['downside']), Decimal('40'))

    def test_market_requires_two_peers_with_same_session_and_prior_filings(self):
        self.closes['BBB']['trading_date'] = '2026-03-03'
        self.assertIn('reason', compute(self.facts, self.rules, self.peers, self.closes)['market_comparables'])
        self.closes['BBB']['trading_date'] = '2026-03-02'
        self.peers['BBB']['facts']['concepts']['diluted_eps']['current']['filed'] = '2026-03-03'
        self.assertIn('reason', compute(self.facts, self.rules, self.peers, self.closes)['market_comparables'])

    def test_quarterly_inputs_are_not_annualized(self):
        self.facts['mode'] = 'quarterly'
        methods = compute(self.facts, self.rules, self.peers, self.closes)
        self.assertTrue(all('reason' in method for method in methods.values()))

    def test_growth_forecast_blends_ytd_with_annual_history_and_peers(self):
        self.rules['growth_method'] = 'annual_ytd_industry'
        ytd = {'label': 'Comparable year to date', 'growth': '.04', 'current_period': '2026-03-31'}
        methods = compute(self.facts, self.rules, self.peers, self.closes, ytd=ytd)
        forecast = methods['pro_forma']['assumptions']['growth_forecast']
        self.assertEqual([row['weight'] for row in forecast['history']], [1, 2])
        self.assertEqual(forecast, methods['market_comparables']['assumptions']['growth_forecast'])
        self.assertEqual(Decimal(forecast['company_trend']), Decimal('.06'))
        self.assertEqual(Decimal(forecast['industry']['growth']), Decimal('.10'))
        self.assertEqual(Decimal(forecast['base']), Decimal('.08'))
        self.assertEqual(Decimal(forecast['downside']), Decimal('0'))
        self.rules['observed_downside'] = True
        revised = compute(self.facts, self.rules, self.peers, self.closes, ytd=ytd)
        for row in revised.values():
            self.assertEqual(Decimal(row['assumptions']['growth_forecast']['downside']), Decimal('.04'))
        methods = compute(self.facts, self.rules, {}, {}, ytd=ytd)
        self.assertIsNone(methods['pro_forma']['assumptions']['growth_forecast']['industry'])

    def test_prepared_kroger_uses_filed_ytd_history_and_industry_benchmark(self):
        row = prepared_case()['valuations']['pro_forma']
        forecast = row['assumptions']['growth_forecast']
        self.assertEqual(len(forecast['history']), 4)
        self.assertEqual(forecast['history'][-1]['current_sales'], '115616000000')
        self.assertEqual(Decimal(forecast['industry']['growth']), Decimal('.01'))
        self.assertEqual(row['assumptions']['forecast_years'], 5)
        self.assertEqual(Decimal(row['base']).quantize(Decimal('.01')), Decimal('54.75'))
        self.assertEqual(Decimal(row['downside']).quantize(Decimal('.01')), Decimal('40.05'))

    def test_five_year_pro_forma_and_two_year_peer_valuation(self):
        self.rules.update(pro_forma_years=5, market_comparable_years=2)
        methods = compute(self.facts, self.rules, self.peers, self.closes)
        pro = methods['pro_forma']
        market = methods['market_comparables']
        self.assertEqual(pro['assumptions']['base_eps_path'], ['5.5', '6.05', '6.655', '7.3205', '8.05255'])
        self.assertEqual(Decimal(pro['base']), Decimal('75'))
        self.assertEqual(market['assumptions']['base_eps_path'], ['5.5', '6.05'])
        self.assertEqual(Decimal(market['base']), Decimal('60'))
        self.assertEqual(Decimal(market['assumptions']['base_present_earnings']), Decimal('0'))
        self.assertEqual(len(market['assumptions']['peers']), 2)

    def test_worksheet_reads_saved_inputs_and_records_both_methods(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            team = root / 'team'
            put(team / 'facts.json', self.facts)
            put(team / 'peers.json', self.peers)
            put(root / 'inputs/peer_closes.json', self.closes)
            data = worksheet.compute(team, {'decision_valuation': self.rules}, None)
            self.assertEqual(data['decision_valuations'], compute(self.facts, self.rules, self.peers, self.closes))
            report = worksheet.render(data)
            self.assertIn('USD 55.00 base, USD 33.33 downside', report)
            self.assertIn('USD 66.00 base, USD 40.00 downside', report)
            self.assertIn('2026-03-02', report)

    def test_saved_report_exposes_only_manifest_matched_valuation(self):
        methods = compute(self.facts, self.rules, self.peers, self.closes)
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            report = folder / 'final_report.md'
            report.write_text('Saved report', encoding='utf-8')
            worksheet = folder / 'worksheet/worksheet.json'
            put(worksheet, {'decision_valuations': methods, 'inputs': {'user_price_USD_per_share': '42'}})
            put(folder / 'manifest.json', {'status': 'completed', 'final_sha256': digest(report),
                                          'artifacts': {'worksheet/worksheet.json': digest(worksheet)}})
            jobs = Jobs(folder)
            result = jobs.summary(folder)
            self.assertEqual(result['valuations'], methods)
            self.assertEqual(result['price'], '42')
            worksheet.write_text(json.dumps({'decision_valuations': {}}), encoding='utf-8')
            self.assertEqual(jobs.summary(folder)['valuations'], {})

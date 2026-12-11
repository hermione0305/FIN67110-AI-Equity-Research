import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from demo_review import inspect_run, PARTS


class DemoReviewTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.run_dir = Path(folder.name)
        self.write('status.json', {'status': 'completed'})
        self.write('team/company.json', {'ticker': 'KR'})
        self.write('team/review_final.json', dict.fromkeys(PARTS, []))
        self.write('team/run_status.json', {
            'status': 'passed', 'number_count': 1, 'semantic_completed': True,
            'unresolved_numbers': 0,
        })
        self.write('team/verification_marks.json', [{'id': 'N1', 'mark': 'correct'}])
        self.write('team/verification_code_checks.json', {'N1': ['correct']})
        self.write('worksheet/worksheet.json', {
            'calculations': {'owner_cash_flow': {'value': '12'}},
            'unavailable': {'per_share_value': 'Missing reviewed share count.'},
        })
        (self.run_dir / 'worksheet/worksheet.md').touch()
        (self.run_dir / 'final_report.md').touch()

    def write(self, name, data):
        path = self.run_dir / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(json.dumps(data), encoding='utf-8')

    def test_verified_numbers_do_not_supply_a_price_or_valuation(self):
        result = inspect_run(self.run_dir)
        self.assertTrue(result['full_report_checks_passed'])
        self.assertEqual(result['client_view'], 'withheld')
        self.assertIn('reference_close', result['valuation_blockers'])
        self.assertIn('per_share_value', result['valuation_blockers'])

    def test_close_receipt_must_match_worksheet_price(self):
        self.write('worksheet/worksheet.json', {
            'inputs': {'user_price_USD_per_share': '66.94'},
        })
        receipt = {'ticker': 'KR', 'close': '70', 'trading_date': '2026-12-02',
                   'source_url': 'https://example.test/close'}
        self.write('inputs/closing_price.json', receipt)
        self.assertIn('reference_close', inspect_run(self.run_dir)['valuation_blockers'])
        self.write('inputs/closing_price.json', {**receipt, 'close': '66.94'})
        self.assertNotIn('reference_close', inspect_run(self.run_dir)['valuation_blockers'])

    def test_report_with_limitations_does_not_pass(self):
        self.write('status.json', {'status': 'completed_with_limitations'})
        self.assertFalse(inspect_run(self.run_dir)['full_report_checks_passed'])

    def test_incomplete_manager_review_does_not_pass(self):
        self.write('team/review_final.json', {})
        self.assertFalse(inspect_run(self.run_dir)['full_report_checks_passed'])

    def test_unresolved_mark_overrides_summary_counts(self):
        self.write('team/verification_marks.json', [{'id': 'N1', 'mark': 'unsupported'}])
        self.assertFalse(inspect_run(self.run_dir)['verifier_clear'])

    def test_prepared_kroger_evidence(self):
        saved = Path(__file__).parent / 'checkpoint_evidence/checkpoint4/kroger'
        result = inspect_run(saved)
        self.assertTrue(result['manager_clear'])
        self.assertTrue(result['verifier_clear'])
        self.assertEqual(result['number_count'], 23)
        self.assertEqual(result['client_view'], 'withheld')

"""Offline lossless repair-context regressions; no model requests."""
from copy import deepcopy
import unittest

from repair_context import compact_repair_packet, expand_repair_packet


class RepairContextTests(unittest.TestCase):
    def packet(self):
        fact = {'source_id': 'fact:revenue', 'kind': 'fact', 'value': -123,
                'quote': 'Revenue -123 USD; end=2025-08-31', 'period_end': '2025-08-31'}
        ratio = {'source_id': 'ratio:growth', 'kind': 'ratio', 'inputs': [fact, fact],
                 'quote': '(-123 / 456 - 1) * 100', 'definition': 'Comparable periods'}
        return {'task': 'Repair Valuation Insights. Manager feedback: retain quarter coverage.',
                'context': {'facts': [fact], 'ratios': [ratio]},
                'expected_output': {'parts': ['Valuation Insights'],
                    'required_metric_ids': ['fact:revenue', 'ratio:growth'],
                    'required_quarter_metric_ids': ['quarter:revenue'],
                    'previous_draft_to_repair': {'parts': [{'title': 'Valuation Insights',
                        'claims': [{'text': 'Revenue fell.', 'evidence': [
                            {'source_id': fact['source_id'], 'quote': fact['quote']}]}]}],
                        'metric_ids': ['fact:revenue', 'ratio:growth'],
                        'metrics': {'fact:revenue': fact, 'ratio:growth': ratio}}}}

    def test_exact_roundtrip_preserves_feedback_sections_claims_metrics_and_sources(self):
        original = self.packet(); snapshot = deepcopy(original)
        compact = compact_repair_packet(original)
        self.assertEqual(expand_repair_packet(compact), original)
        self.assertEqual(original, snapshot)
        self.assertEqual(compact['task'], original['task'])
        self.assertEqual(compact['expected_output']['previous_draft_to_repair']['parts'],
                         original['expected_output']['previous_draft_to_repair']['parts'])
        self.assertEqual(compact['context']['ratios'][0]['inputs'][0],
                         {'$repair_source_ref': '/context/facts/0'})

    def test_differing_value_period_quote_or_definition_is_never_discarded(self):
        for key, value in [('value', 124), ('period_end', '2026-08-30'),
                           ('quote', 'Different evidence'), ('definition', 'Different basis')]:
            with self.subTest(key=key):
                original = self.packet()
                original['expected_output']['previous_draft_to_repair']['metrics'] = deepcopy(
                    original['expected_output']['previous_draft_to_repair']['metrics'])
                record = original['expected_output']['previous_draft_to_repair']['metrics']['fact:revenue']
                record[key] = value
                compact = compact_repair_packet(original)
                self.assertEqual(expand_repair_packet(compact), original)
                self.assertEqual(compact['expected_output']['previous_draft_to_repair']['metrics']['fact:revenue'], record)

    def test_pointer_escaping_and_nested_references(self):
        original = self.packet()
        original['context']['a/b~c'] = original['context'].pop('facts')
        self.assertEqual(expand_repair_packet(compact_repair_packet(original)), original)

    def test_manager_packs_financial_repair_only(self):
        import tempfile
        from pathlib import Path
        from research_roles import StrategyManager, FINANCIAL, CATALOGUE
        from test_research_roles import FixtureDesk, FakeCalls
        with tempfile.TemporaryDirectory() as folder:
            manager = StrategyManager(FixtureDesk(Path(folder)), 'offline-key',
                                      'fixture-model', calls=FakeCalls())
            manager.plan = {FINANCIAL: {'task': 'Analyze financial evidence.',
                'context': CATALOGUE[FINANCIAL], 'expected_output': 'Cited analysis.'}}
            initial = manager.packet(FINANCIAL)
            self.assertNotIn('repair_source_reference_rules', initial['expected_output'])
            manager.outputs[FINANCIAL] = self.packet()['expected_output']['previous_draft_to_repair']
            repaired = manager.packet(FINANCIAL, feedback=['Keep all quarterly metrics.'])
            self.assertIn('repair_source_reference_rules', repaired['expected_output'])
            self.assertEqual(expand_repair_packet(repaired)['expected_output']['previous_draft_to_repair'],
                             manager.outputs[FINANCIAL])

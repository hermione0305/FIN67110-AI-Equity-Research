import unittest

from source_table_context import pack_source_tables, pack_dense_tables, unpack_source_tables


class SourceTableTests(unittest.TestCase):
    def test_roundtrip_preserves_distinct_records_and_missing_fields(self):
        packet = {'task': 'Read both periods', 'context': {
            'mda': [{'source_id': '10-K:L7', 'kind': 'line', 'quote': 'Revenue $12 million',
                     'period_end': '2026-09-30', 'unit': None},
                    {'source_id': '10-K:L8', 'kind': 'line', 'quote': 'Prior $9 million',
                     'period_end': '2025-09-30'},
                    {'source_id': '10-K:L9', 'kind': 'line', 'quote': '', 'unit': 'USD'}],
            'other': ['keep', 'this']}, 'expected_output': {'parts': ['Overview']}}
        original = repr(packet)
        packed = pack_source_tables(packet)
        self.assertEqual(unpack_source_tables(packed), packet)
        self.assertEqual(repr(packet), original)
        self.assertEqual(len(packed['context']['mda']['records']), 3)

    def test_dense_rows_round_trip_and_reject_malformed(self):
        packet={'task':'retain all','context':{'mda':[
          {'source_id':'a','kind':'line','quote':'one','document':'10-K'},
          {'source_id':'b','kind':'line','quote':'two','document':'10-K'}]},'expected_output':{}}
        packed=pack_dense_tables(packet)
        self.assertEqual(packed['context']['mda']['encoding'],'source_record_table_v2')
        self.assertEqual(unpack_source_tables(packed),packet)
        packed['context']['mda']['records'][0].pop()
        with self.assertRaises(ValueError):unpack_source_tables(packed)

    def test_invalid_row_is_rejected(self):
        packet = {'context': {'mda': [{'source_id': 'x', 'kind': 'line', 'quote': 'a'}]},
                  'expected_output': {}}
        packed = pack_source_tables(packet)
        packed['context']['mda']['records'][0]['kind'] = 'forged'
        with self.assertRaises(ValueError):
            unpack_source_tables(packed)

    def test_boolean_and_numeric_values_are_not_coalesced(self):
        packet={'context':{'rows':[{'source_id':'a','kind':'line','quote':'a','filing_period_end':True},
                                   {'source_id':'b','kind':'line','quote':'b','filing_period_end':1}]},
                'expected_output':{}}
        packed=pack_source_tables(packet)
        self.assertNotIn('filing_period_end',packed['context']['rows']['shared_fields'])
        rows=unpack_source_tables(packed)['context']['rows']
        self.assertIs(type(rows[0]['filing_period_end']),bool)
        self.assertIs(type(rows[1]['filing_period_end']),int)


if __name__ == '__main__':
    unittest.main()

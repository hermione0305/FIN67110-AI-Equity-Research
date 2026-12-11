"""Lossless tabular packing of repeated source records for model context."""
from copy import deepcopy
import json

RULE = ('Some context groups are encoded as source_record_table objects. Each group has '
        'shared_fields and records. Each record is a dictionary with its own source_id '
        'and quote; its complete original fields are the union of shared_fields and '
        'that dictionary. Cite the exact source_id value next to its quote, never the '
        'word source_id or quote. Do not combine rows or invent absent fields. '
        'All records in these tables are retained. If an excerpt policy is supplied, it still applies.')


def pack_source_tables(packet):
    packed = deepcopy(packet)
    for group, records in packed.get('context', {}).items():
        if not (isinstance(records, list) and records and all(
                isinstance(row, dict) and 'source_id' in row and 'kind' in row for row in records)):
            continue
        shared = {key: value for key, value in records[0].items()
                  if key in ('kind', 'document', 'filing', 'filing_period_end') and
                  all(key in record and json.dumps(record[key],sort_keys=True)==json.dumps(value,sort_keys=True)
                      for record in records)}
        rows = [{key: value for key, value in record.items() if key not in shared}
                for record in records]
        packed['context'][group] = {'encoding': 'source_record_table_v1',
                                    'shared_fields': shared, 'records': rows}
    packed.setdefault('expected_output', {})['source_record_table_rules'] = RULE
    return packed


def unpack_source_tables(packet):
    unpacked = deepcopy(packet)
    for group, table in unpacked.get('context', {}).items():
        if not isinstance(table, dict) or table.get('encoding') not in {'source_record_table_v1','source_record_table_v2'}:
            continue
        records = []
        for row in table['records']:
            if table['encoding'] == 'source_record_table_v2':
                fields = table.get('fields', [])
                if not isinstance(fields, list) or len(fields) != len(set(fields)) or not isinstance(row, list) or len(row) != len(fields):
                    raise ValueError('Invalid positional source table record')
                row = dict(zip(fields, row))
            if not isinstance(row, dict) or set(row) & set(table['shared_fields']):
                raise ValueError('Invalid source table record')
            records.append({**table['shared_fields'], **row})
        unpacked['context'][group] = records
    unpacked['expected_output'].pop('source_record_table_rules', None)
    return unpacked


def pack_dense_tables(packet):
    """Pack uniform source-record tables into lossless positional rows."""
    packed = pack_source_tables(packet)
    for table in packed.get('context', {}).values():
        if not isinstance(table, dict) or table.get('encoding') != 'source_record_table_v1':
            continue
        rows = table['records']
        fields = list(rows[0]) if rows else []
        if not fields or not all(set(row) == set(fields) for row in rows):
            continue
        table['encoding'] = 'source_record_table_v2'
        table['fields'] = fields
        table['records'] = [[row[key] for key in fields] for row in rows]
    packed.setdefault('expected_output', {})['source_record_table_rules'] = (
        'Some context groups are source record tables. Each has shared_fields and records. '
        'In source_record_table_v1 each row is a dictionary. In source_record_table_v2 '
        'each row is an array whose values correspond in order to the fields array. '
        'Combine named row fields with shared_fields to recover the exact original record. '
        'Cite each exact source_id beside its quote; never combine rows or invent fields. '
        'All records in these tables are retained. If an excerpt policy is supplied, it still applies.')
    return packed

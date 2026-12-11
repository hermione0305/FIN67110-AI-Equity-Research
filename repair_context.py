"""Lossless source-record references for Financial Analyst repair packets."""
from copy import deepcopy
import json


REFERENCE_RULE = (
    'Repair context uses {"$repair_source_ref":"/context/..."} for exact duplicate '
    'source records. Resolve each JSON Pointer against this same packet; the full '
    'record at that path supplies every original field, quote, input and source. '
    'These references do not replace quotations in your output: copy the original '
    'literal quote and source_id. No evidence has been omitted.'
)


def compact_repair_packet(packet):
    """Intern only identical full source records; retain every distinct record.

    First occurrences stay inline. Paths use standard JSON Pointer escaping.
    Claims, feedback, required IDs and section structure are never projected out.
    """
    seen = {}

    def walk(value, path):
        if isinstance(value, dict):
            if 'source_id' in value and 'kind' in value:
                key = json.dumps(value, sort_keys=True, ensure_ascii=False)
                if key in seen:
                    return {'$repair_source_ref': seen[key]}
                seen[key] = path
            return {key: walk(item, path + '/' + key.replace('~', '~0').replace('/', '~1'))
                    for key, item in value.items()}
        if isinstance(value, list):
            return [walk(item, path + '/' + str(index)) for index, item in enumerate(value)]
        return deepcopy(value)

    result = walk(packet, '')
    result['expected_output']['repair_source_reference_rules'] = REFERENCE_RULE
    return result


def expand_repair_packet(packet):
    """Offline round-trip check: restore every field before reference packing."""
    def walk(value):
        if isinstance(value, dict):
            if set(value) == {'$repair_source_ref'}:
                target = packet
                for token in value['$repair_source_ref'].split('/')[1:]:
                    token = token.replace('~1', '/').replace('~0', '~')
                    target = target[int(token)] if isinstance(target, list) else target[token]
                return walk(target)
            return {key: walk(item) for key, item in value.items()}
        if isinstance(value, list):
            return [walk(item) for item in value]
        return deepcopy(value)

    result = walk(packet)
    result['expected_output'].pop('repair_source_reference_rules', None)
    return result

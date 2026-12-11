"""Four isolated model roles, dispatched and checked by a Strategy Manager.

No role can read files, fetch data, or share a model conversation with another role.
Only the Financial Analyst has a tool: an allowlisted Python calculator.
"""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
from datetime import date
import json
import re
from quote_matching import quote_matches, direct_quote_matches, has_ellipsis
from period_binding import quote_token_span, expand_ellipsis_quote, snap_quote_to_sentences, align_edge_punctuation
from quarterly_evidence import quarter_records, QUARTER_IDS
from repair_context import compact_repair_packet

from equity_desk import ROOT, CONCEPTS, index_details, number, save_json

RESEARCH = 'Research Analyst'
FINANCIAL = 'Financial Analyst'
ADVISOR = 'Investment Advisor'
MANAGER = 'Strategy Manager'
PARTS = ['Overview', 'Market Positioning and Growth Outlook', 'Valuation Insights',
         'Future Developments and Strategic Recommendations', 'Investment Recommendation']
OWNERS = {PARTS[0]: RESEARCH, PARTS[1]: RESEARCH, PARTS[2]: FINANCIAL,
          PARTS[3]: RESEARCH, PARTS[4]: ADVISOR}

# The instruction files are the single source of truth for both the new Flow
# and the retained low-level source/validation helpers.
INSTRUCTIONS = {role: (ROOT / 'roles' / (role.lower().replace(' ', '_') + '.md')).read_text(encoding='utf-8')
                for role in (RESEARCH, FINANCIAL, ADVISOR, MANAGER)}


def obj(properties):
    return {'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False}


def arr(items):
    return {'type': 'array', 'items': items}


STRING = {'type': 'string'}
EVIDENCE = obj({'source_id': STRING, 'quote': STRING})
CLAIM = obj({'text': STRING, 'evidence': arr(EVIDENCE), 'calculation_ids': arr(STRING)})


def analyst_schema(titles):
    claim = deepcopy(CLAIM)
    claim['properties']['text']['minLength'] = 1
    claim['properties']['evidence']['minItems'] = 1
    parts = arr(obj({'title': {'type': 'string', 'enum': titles},
                     'claims': {**arr(claim), 'minItems': 1}}))
    parts.update(minItems=len(titles), maxItems=len(titles))
    return obj({'parts': parts, 'metric_ids': arr(STRING)})


ADVISOR_SCHEMA = obj({'thesis': STRING, 'recommendation': {'type': 'string', 'enum': ['Buy', 'Hold', 'Sell']},
                      'deciding_metric_id': STRING, 'rationale': STRING})
MANAGER_REVIEW_RULES = [
    'Judge each part by the role limits below. Never ask a role for something its limits forbid.',
    'Research Analyst and Financial Analyst claim text contains no digits. Numbers appear only in cited source records and saved metrics. Never ask for a quantitative impact, a figure or a percentage inside claim prose.',
    'For ratio claims, require the Python calculation_id to match the cited ratio. The final report renders the saved arithmetic on its own line; do not require arithmetic or digits in model-authored claim text.',
    'The Investment Advisor rationale carries no citations and no digits; Python renders the deciding metric and its evidence. Pass the rationale when it begins with Insight:, relates to the chosen deciding metric, and states in words a condition that would change the view. Do not fail it for a missing source, forecast, outlook or analyst projection, and do not ask for one.',
    'For the Advisor, check that the rationale uses the Financial Analyst deciding metric and a relevant Research Analyst driver or limitation. The roles do not provide inline citations in the Advisor sentence; their evidence is saved and displayed in the report.',
    'Only filing-supported evidence in the saved sources can ground a claim. Fail a claim that asserts a forecast or cause the sources do not show. Do not ask any role to add outside information.',
]

REVIEW_SCHEMA = obj({'checks': arr(obj({'part': {'type': 'string', 'enum': PARTS},
                                      'passed': {'type': 'boolean'}, 'issues': arr(STRING)}))})
CATALOGUE = {RESEARCH: ['business', 'mda', 'release'],
             FINANCIAL: ['facts', 'ratios', 'quarter', 'peers', 'definitions', 'price'],
             ADVISOR: ['research_analyst', 'financial_analyst']}
PLAN_SCHEMA = obj({role: obj({'task': STRING, 'context': arr({'type': 'string', 'enum': ids}),
                            'expected_output': STRING}) for role, ids in CATALOGUE.items()})
EXTRA_RATIOS = {
    'net_margin_pct': ('net_income', 'revenue', 100),
    'cash_conversion_pct': ('operating_cash_flow', 'net_income', 100),
    'capex_to_revenue_pct': ('capex', 'revenue', 100),
}
TOOL = {'type': 'function', 'name': 'calculator', 'description':
        'Calculate an extra ratio in Python from approved facts. No model-supplied numerical operands.',
        'strict': True, 'parameters': obj({'ratio': {'type': 'string', 'enum': list(EXTRA_RATIOS)},
                                          'entity': STRING,
                                          'period': {'type': 'string', 'enum': ['current', 'prior']}})}


def section_ranges(text, item):
    """Choose the longest Item section, avoiding the short table-of-contents copy."""
    lines = text.splitlines()
    headings = []
    for i, line in enumerate(lines):
        match = re.match(r'^\W*i\s*t\s*e\s*m\s+(\d{1,2}[A-C]?)\b', line, re.I)
        if match:
            headings.append((i, match[1].upper()))
    ranges = []
    for position, (start, label) in enumerate(headings):
        if label != item:
            continue
        stop = next((index for index, other in headings[position+1:] if other != item), len(lines))
        ranges.append((start, stop))
    if not ranges:
        raise ValueError(f'Cannot locate Item {item} in 10-K text. No full-document substitution was made.')
    start, stop = max(ranges, key=lambda r: sum(len(s) for s in lines[r[0]:r[1]]))
    if sum(len(s) for s in lines[start:stop]) < 150:
        raise ValueError(f'Item {item} is too short to distinguish it from the contents page.')
    return list(range(start, stop))


def line_record(document, lines, i, accession, period):
    return {'source_id': f'{document}:L{i+1}', 'kind': 'line', 'quote': lines[i],
            'document': document, 'line': i+1, 'filing': accession,
            'filing_period_end': period, 'period_end': None}


def exhibit_mda_ranges(text):
    """Find MD&A in an incorporated annual-report exhibit, without using other sections."""
    try:
        return section_ranges(text, '7')
    except ValueError:
        pass
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if re.match(
        r'^\W*management[’\']?s?\s+discussion\b', line, re.I)]
    stops = [i for i, line in enumerate(lines) if re.match(
        r'^\W*(?:consolidated\s+(?:income|statement|balance)|report\s+of\s+independent)', line, re.I)]
    candidates = [(start, next((end for end in stops if end > start), len(lines))) for start in starts]
    if not candidates:
        raise ValueError('Cannot locate MD&A in the incorporated annual-report exhibit.')
    start, stop = max(candidates, key=lambda pair: sum(len(line) for line in lines[pair[0]:pair[1]]))
    if sum(len(line) for line in lines[start:stop]) < 150:
        raise ValueError('Incorporated MD&A section is too short to identify safely.')
    return list(range(start, stop))


def fact_record(entity, name, period, row):
    source_id = f'fact:{entity}:{name}:{period}'
    if not row:
        return {'source_id': source_id, 'kind': 'missing', 'quote': f'{name} {period}: unavailable', 'value': None}
    quote = (f"{name} = {number(row['val'])} {row['unit']}; {row['tag']}; "
             f"start={row.get('start', 'instant')}; end={row['end']}; filing={row['accn']}")
    if row.get('period_kind'):quote = row['period_kind']+' '+period+': '+quote
    return {'source_id': source_id, 'kind': 'fact', 'quote': quote, 'value': row['val'],
            'tag': row['tag'], 'period_start': row.get('start'), 'period_end': row['end'],
            'filing': row['accn'], 'unit': row['unit'], 'filing_url': row['filing_url']}


RATIO_INPUTS = {
    'revenue_growth_pct': [('revenue', 'current'), ('revenue', 'prior')],
    'operating_margin_pct': [('operating_income', 'current'), ('revenue', 'current')],
    'return_on_average_equity_pct': [('net_income', 'current'), ('equity', 'current'), ('equity', 'prior')],
    'debt_to_equity': [('long_term_debt', 'current'), ('current_debt', 'current'), ('equity', 'current')],
    'free_cash_flow_USD': [('operating_cash_flow', 'current'), ('capex', 'current')],
    'price_to_earnings': [('diluted_eps', 'current')],
}


def ratio_record(entity, name, result, sources, inputs, period_end):
    provenance = [deepcopy(sources[key]) for key in inputs if key in sources]
    return {'source_id': f'ratio:{entity}:{name}', 'kind': 'ratio', 'value': result['value'],
            'quote': f"{name}: {result['arithmetic']}", 'arithmetic': result['arithmetic'],
            'period_end': period_end, 'inputs': provenance}


class SourceBundle:
    @classmethod
    def unavailable(cls, desk):
        """Retain the bundle interface after a recorded source failure.

        Empty entities make the normal calculator reject every request. No
        source, numerical input or required metric is fabricated here.
        """
        bundle = cls.__new__(cls)
        bundle.desk = desk
        bundle.sources = {}
        bundle.groups = {group: [] for groups in CATALOGUE.values() for group in groups}
        bundle.entities = {}
        bundle.required_metrics = []
        bundle.required_quarter_metrics = []
        bundle.release_period = {'status': 'unavailable',
            'reason': 'No latest earnings-release quarter is available in the saved evidence. Do not infer a period or substitute annual facts.'}
        bundle.additional_documents = []
        return bundle

    def __init__(self, desk):
        self.desk = desk
        self.sources = {}
        self.groups = {key: [] for key in CATALOGUE[RESEARCH] + CATALOGUE[FINANCIAL]}
        self.entities = {'subject': desk.facts()}
        self.required_metrics = []
        self.required_quarter_metrics = []
        self.release_period = {'status': 'unavailable',
            'reason': 'The selected earnings release did not establish a comparable current/prior quarter pair and GAAP diluted EPS. Do not infer a period or substitute annual facts.'}
        self.additional_documents = []
        folder = desk.folder()
        selections = desk.selections()
        if self.entities['subject'].get('mode')=='quarterly':
            from quarterly_mode import populate_bundle
            populate_bundle(self,desk)
            return
        self.add('facts', {'source_id': 'identity:subject', 'kind': 'identity',
                          'quote': 'Subject: ' + desk.company()['title'] + '; ticker=' + desk.args.ticker})
        annual = (folder / '10-K.txt').read_text(encoding='utf-8').splitlines()
        release = (folder / 'earnings_release_99_1.txt').read_text(encoding='utf-8').splitlines()
        for group, item in [('business', '1'), ('mda', '7')]:
            indices = section_ranges('\n'.join(annual), item)
            section = '\n'.join(annual[i] for i in indices)
            document, section_lines = '10-K', annual
            if group == 'mda' and len(section) < 1200 and re.search(r'(incorporat|refer\s+to)', section, re.I):
                document, section_lines, indices = self.incorporated_mda(selections['10-K'])
            for i in indices:
                self.add(group, line_record(document, section_lines, i, selections['10-K']['accessionNumber'],
                                           selections['10-K'].get('reportDate')))
        for i in range(len(release)):
            self.add('release', line_record('earnings_release_99_1', release, i,
                                           selections['8-K']['accessionNumber'], selections['8-K'].get('reportDate')))
        # Include exactly the line-locator context plus explicit period/definition lines.
        matches = json.loads((folder / 'release_lines.json').read_text(encoding='utf-8'))
        quarter_indices = set()
        for entries in matches.values():
            for entry in entries:
                i = entry['line'] - 1
                quarter_indices.update(range(max(0, i-5), min(len(release), i+5)))
                for j in range(max(0, i-100), i):
                    if (re.search(r'(months\s+ended|years?\s+ended|except.*per.share)', release[j], re.I)
                            and len(release[j]) < 400):
                        # Keep the year/unit rows beneath period headings, too.
                        quarter_indices.update(range(j, min(len(release), j+4)))
                for label in entry.get('period_labels', []):
                    quarter_indices.update(j for j, line in enumerate(release) if line == label)
        for i, line in enumerate(release):
            if re.search(r'(GAAP|non.GAAP|continuing.operations|assessed.tax|noncontrolling|current.maturit)', line, re.I):
                for j in range(max(0, i-1), min(len(release), i+2)):
                    self.add('definitions', line_record('earnings_release_99_1', release, j,
                             selections['8-K']['accessionNumber'], selections['8-K'].get('reportDate')))
        for i in sorted(quarter_indices):
            self.add('quarter', line_record('earnings_release_99_1', release, i,
                     selections['8-K']['accessionNumber'], selections['8-K'].get('reportDate')))
        self.required_quarter_metrics=list(QUARTER_IDS)
        currency=(desk.facts()['concepts']['revenue']['current'] or {}).get('unit')
        quarter=quarter_records('\n'.join(release),matches,selections['8-K']['accessionNumber'],currency)
        for record in quarter.values():
            self.add('quarter',record)
            self.required_metrics.append(record['source_id'])
        save_json(folder/'quarterly_facts.json',quarter)
        current_revenue = quarter.get(QUARTER_IDS[0], {})
        prior_revenue = quarter.get(QUARTER_IDS[1], {})
        current_eps = quarter.get(QUARTER_IDS[2], {})
        if all(row.get('value') is not None for row in (current_revenue, prior_revenue, current_eps)):
            self.release_period = {
                'status': 'resolved',
                'basis': 'Latest-quarter period extracted from the selected 8-K Exhibit 99.1; annual 10-K facts remain historical context.',
                'form': '8-K Exhibit 99.1',
                'accession': selections['8-K']['accessionNumber'],
                'accepted_at': selections['8-K'].get('acceptanceDateTime'),
                'report_date': selections['8-K'].get('reportDate'),
                'period_end': current_revenue.get('period_end'),
                'duration': current_revenue.get('duration'),
                'current_revenue_id': QUARTER_IDS[0],
                'prior_comparable_revenue_id': QUARTER_IDS[1],
                'quarter_growth_id': QUARTER_IDS[3],
                'gaap_diluted_eps_id': QUARTER_IDS[2],
            }
        save_json(folder/'release_period.json', self.release_period)
        self.add_facts('subject', desk.facts(), 'facts')
        price = desk.args.price
        self.add('price', {'source_id': 'input:price', 'kind': 'price', 'value': price,
                          'quote': f'User-supplied price = {number(price)} USD/share; run time={desk.stamp}',
                          'filing': 'user input, not an SEC filing', 'period_end': desk.stamp})
        calculations = json.loads((folder / 'calculations.json').read_text(encoding='utf-8'))
        for name, result in calculations.items():
            inputs = [f'fact:subject:{concept}:{period}' for concept, period in RATIO_INPUTS[name]]
            if name == 'price_to_earnings':
                inputs.append('input:price')
            self.add('ratios', ratio_record('subject', name, result, self.sources, inputs,
                                            desk.facts()['current_period']['end']))
            self.required_metrics.append(f'ratio:subject:{name}')
        peers_path = folder / 'peers.json'
        peers = json.loads(peers_path.read_text(encoding='utf-8')) if peers_path.exists() else {}
        for ticker, peer in peers.items():
            if 'facts' not in peer:
                self.add('peers', {'source_id': f'peer_error:{ticker}', 'kind': 'missing',
                                  'quote': 'Peer data unavailable: ' + ticker, 'value': None})
                continue
            entity = peer['company']['cik']
            self.add('peers', {'source_id': f'identity:{entity}', 'kind': 'identity',
                              'quote': 'Peer: ' + peer['company']['title'] + '; ticker=' + ticker})
            self.entities[entity] = peer['facts']
            self.add_facts(entity, peer['facts'], 'peers')
            inputs = [f'fact:{entity}:{name}:current' for name in ('operating_income', 'revenue')]
            record = ratio_record(entity, 'operating_margin_pct', peer['operating_margin_pct'], self.sources,
                                  inputs, peer['facts']['current_period']['end'])
            self.add('peers', record)
            self.required_metrics.append(record['source_id'])
        # Taxonomy definitions and all matching candidate tags expose alternate definitions.
        for entity, facts in self.entities.items():
            path = folder / ('companyfacts_raw.json' if entity == 'subject' else f'peer_{entity}_companyfacts_raw.json')
            raw = json.loads(path.read_text(encoding='utf-8'))
            for name, (unit, duration, tags) in CONCEPTS.items():
                for tag in tags:
                    definition = raw.get('facts', {}).get('us-gaap', {}).get(tag)
                    if not definition:
                        continue
                    record = {'source_id': f'definition:{entity}:{tag}', 'kind': 'definition',
                              'quote': definition.get('description', definition.get('label', tag)),
                              'tag': f'us-gaap:{tag}', 'filing': 'SEC companyfacts taxonomy metadata',
                              'selected': facts['concepts'][name]['selected_tag'] == f'us-gaap:{tag}'}
                    self.add('definitions', record)
        save_json(folder / 'role_sources.json', self.sources)
        save_json(folder / 'additional_filings_read.json', self.additional_documents)

    def incorporated_mda(self, filing):
        index_url = filing['index_url']
        _, documents = index_details(self.desk.client.get(index_url).content, index_url)
        exhibits = [entry for entry in documents if re.fullmatch(r'EX-13(?:\.\d+)?', entry['type'], re.I)]
        for position, entry in enumerate(exhibits, 1):
            document = f'10-K_exhibit_13_{position}'
            text = self.desk.download(document, entry['url'])
            try:
                indices = exhibit_mda_ranges(text)
            except ValueError:
                continue
            self.additional_documents.append({'document': document, 'filing': filing['accessionNumber'],
                                              'url': entry['url'], 'purpose': 'Incorporated Item 7 MD&A'})
            return document, text.splitlines(), indices
        raise ValueError('Item 7 refers to incorporated MD&A, but no identifiable MD&A in Exhibit 13 was found.')

    def add(self, group, record):
        self.sources[record['source_id']] = record
        if record['source_id'] not in self.groups[group]:
            self.groups[group].append(record['source_id'])

    def add_facts(self, entity, facts, group):
        for name, concept in facts['concepts'].items():
            for period in facts.get('period_keys',('current', 'prior')):
                record = fact_record(entity, name, period, concept[period])
                self.add(group, record)
                self.required_metrics.append(record['source_id'])

    def context(self, groups):
        return {group: [self.sources[key] for key in self.groups[group]] for group in groups}

    def calculator(self, arguments):
        if set(arguments) != {'ratio', 'entity', 'period'}:
            raise ValueError('Calculator requires ratio, entity and period only.')
        name, entity, period = (arguments[k] for k in ('ratio', 'entity', 'period'))
        if name not in EXTRA_RATIOS or entity not in self.entities or period not in {'current', 'prior'}:
            raise ValueError('Unsupported calculator request.')
        numerator, denominator, scale = EXTRA_RATIOS[name]
        keys = [f'fact:{entity}:{concept}:{period}' for concept in (numerator, denominator)]
        a, b = (self.sources[key].get('value') for key in keys)
        if a is None or b is None or b == 0:
            result = {'value': None, 'arithmetic': 'unavailable: missing operand or zero denominator'}
        else:
            value = Decimal(str(a)) / Decimal(str(b)) * Decimal(scale)
            result = {'value': float(value), 'arithmetic': f'{number(a)} / {number(b)} * {scale} = {number(float(value))}'}
        record = ratio_record(entity, f'{name}:{period}', result, self.sources, keys,
                              self.entities[entity][f'{period}_period']['end'] if self.entities[entity][f'{period}_period'] else None)
        self.add('ratios', record)
        return record


class ModelCalls:
    """Compatibility entry point using the same Purdue-only, bounded single-call client."""
    def __init__(self, api_key, model, folder, client=None):
        from team_runtime import SingleCalls
        self.calls = SingleCalls(api_key,folder,client=client,model=model)

    def call(self, role, packet, schema, calculator=None):
        # The Flow supplies calculator results before the model visit. No tool
        # continuation, Responses endpoint, or alternate provider is used here.
        return self.calls.call(role,packet,schema)


def part_claims(output, title):
    return [claim for part in output.get('parts', []) if part.get('title') == title
            for claim in part.get('claims', [])]


def quote_issue(key, quote):
    """Repair feedback for a quote that is not a literal piece of its source line."""
    message = 'A quote is absent from the assigned source line or source record: ' + str(key)
    if has_ellipsis(quote):
        return message + '. The quote contains an ellipsis. Quote one contiguous excerpt of record.quote, with no "..." or "\u2026" and no skipped words. One whole sentence is safe.'
    if str(quote).strip():
        return message + '. The quote is not an exact contiguous excerpt of record.quote. Do not drop, add or reorder words, even inside a list. Copy one whole sentence of record.quote.'
    return message


def check_claim(claim, sources, allowed, role):
    issues = []
    if not claim.get('text', '').strip() or not claim.get('evidence'):
        issues.append('Every claim needs text and a source quote.')
    if role in (RESEARCH, FINANCIAL) and re.search(r'\d', claim.get('text', '')):
        found=list(dict.fromkeys(token.strip('.,;:()"\'') for token in re.findall(r'\S*\d\S*', claim.get('text', ''))))
        issues.append('Put numbers in cited source records/metrics, not model-authored claim prose. '
                      'Remove every digit from claim.text; found: '+', '.join(found)+'. '
                      'Write SEC form names in words: "annual report" for 10-K, '
                      '"quarterly report" for 10-Q, "earnings release" for 8-K.')
    if role in (RESEARCH, FINANCIAL):
        text = re.sub(r'\b(?:U\.S|e\.g|i\.e|etc|Inc|Co|Mr|Mrs|Dr|vs)\.', '', claim.get('text', '').strip())
        sentence_ends = re.findall(r'[.!?][\"\']?(?:\s+|$)', text)
        if len(sentence_ends) > 1:
            issues.append('Split distinct propositions into separate claim records, each with its own evidence.')
    if role == FINANCIAL and not peer_pe_supported(claim,sources):
        issues.append('Peer P/E comparison lacks cited Python P/E results with saved prices and annual diluted EPS for subject and peers.')
    for citation in claim.get('evidence', []):
        key, quote = citation.get('source_id'), citation.get('quote', '')
        source = sources.get(key)
        if (key not in allowed or not source or not quote.strip()
                or not direct_quote_matches(quote, source.get('quote', ''))
                or len(quote.strip()) < min(12, len(source.get('quote', '').strip()))):
            issues.append(quote_issue(key, quote))
        elif role == RESEARCH and source['kind'] != 'line':
            issues.append('Research claims must quote a document line.')
        elif source.get('source_class')=='skill-output' and re.search(r'\d',claim.get('text','')) and not direct_quote_matches(claim['text'],source['quote']):
            issues.append('A numerical skill claim must be a literal file excerpt; roles cannot recompute or derive skill numbers.')
    ratio_records = {c['source_id']:sources[c['source_id']] for c in claim.get('evidence', [])
                     if sources.get(c['source_id'], {}).get('kind') == 'ratio'}
    unavailable = {key for key,source in ratio_records.items() if source.get('value') is None}
    calculations = set(claim.get('calculation_ids', []))
    if role == RESEARCH and calculations:
        issues.append('Research cannot introduce calculations.')
    if role == FINANCIAL and ratio_records.keys() - unavailable != calculations - unavailable:
        issues.append('Every ratio citation must have its Python calculation_id and arithmetic.')
    for key in calculations:
        if key not in allowed or sources.get(key, {}).get('kind') != 'ratio':
            issues.append('Unknown Python calculator result: ' + key)
    return issues


def peer_pe_supported(claim,sources):
    text=claim.get('text','')
    pe=re.search(r'\bP\s*/\s*E\b|price[\s\u2010\u2011-]+to[\s\u2010\u2011-]+earnings|earnings\s+multiple',text,re.I)
    comparison=re.search(r'peer|competitor|industry|sector',text,re.I)
    if not (pe and comparison): return True
    if re.search(r'\b(?:unavailable|not available|not supported)\b',text,re.I) and not re.search(
            r'\b(?:high|low|higher|lower|premium|discount|above|below|cheaper|expensive)\b',text,re.I): return True
    supported=set()
    for citation in claim.get('evidence',[]):
        record=sources.get(citation.get('source_id'),{})
        parts=record.get('source_id','').split(':')
        if (len(parts)!=3 or parts[0]!='ratio' or parts[2]!='price_to_earnings'
                or record.get('kind')!='ratio' or record.get('value') is None): continue
        operands=record.get('inputs',[])
        prices=[r for r in operands if r.get('kind')=='price' and r.get('value') is not None
                and (r.get('entity') or ('subject' if r.get('source_id')=='input:price' else None))==parts[1]]
        eps=[r for r in operands if r.get('kind')=='fact' and r.get('tag')=='us-gaap:EarningsPerShareDiluted'
             and r.get('source_id','').startswith('fact:'+parts[1]+':') and r.get('unit')=='USD/shares'
             and r.get('value') is not None and r.get('period_start') and r.get('period_end')]
        annual=[]
        for row in eps:
            try:
                if 300<=(date.fromisoformat(row['period_end'])-date.fromisoformat(row['period_start'])).days<=400:
                    annual.append(row)
            except ValueError: pass
        if prices and annual:
            supported.add(parts[1])
    return 'subject' in supported and len(supported)>1


class StrategyManager:
    def __init__(self, desk, api_key, model, calls=None):
        self.desk = desk
        self.bundle = SourceBundle(desk)
        self.calls = calls or ModelCalls(api_key, model, desk.folder())
        self.outputs = {}
        self.plan = None

    def packet(self, role, titles=None, feedback=None):
        assignment = self.plan[role]
        if role == ADVISOR:
            context = {'research_analyst': self.outputs[RESEARCH], 'financial_analyst': {key:value for key,value in self.outputs[FINANCIAL].items()
                                              if key != 'statement_metrics'}}
        else:
            context = self.bundle.context(assignment['context'])
        if role in (RESEARCH, FINANCIAL) and getattr(self.desk.args, 'check_draft_numbers', False):
            # Numeric analysis uses the structured, period-bound records.
            # Keep original evidence unchanged and filter only the model's input.
            context = {
                group: [
                    record for record in records
                    if record.get('kind') != 'line'
                    or record.get('source_class') == 'skill-output'
                    or not any(character.isdecimal() for character in record.get('quote', ''))
                ]
                for group, records in context.items()
            }
        task = assignment['task']
        if feedback:
            task += '\nRevise only these failing parts once. Issues: ' + json.dumps(feedback)
        expected = {'instructions': assignment['expected_output'],
                    'parts': titles or [part for part in PARTS if OWNERS[part] == role],
                    'required_metric_ids': self.bundle.required_metrics if role == FINANCIAL else []}
        if role == ADVISOR:
            expected['format_rules'] = [
                'Select one available deciding_metric_id from the Financial Analyst metrics.',
                'Keep thesis and rationale free of digits. Python renders the deciding number and its evidence.',
                'Start rationale with Insight: and give an evidence-based condition for reconsideration in words.',
                'In the rationale, connect the Financial Analyst deciding metric to one relevant filing-supported driver or limitation from the Research Analyst. Do not cite or add numeric values; those sources remain visible in the report.',
                'Do not turn a review instruction into a numerical threshold or a financial claim.',
            ]
        if role in (RESEARCH, FINANCIAL):
            expected['latest_earnings_release_period'] = deepcopy(self.bundle.release_period)
            expected['period_priority'] = (
                'If status is resolved, lead with the latest earnings-release quarter identified above. The annual 10-K is historical context only; label its fiscal period and never present it as current results. Cite release period-specific IDs where available. If status is unavailable, state that limitation and do not guess or substitute annual values.')
        if role==RESEARCH and getattr(self.bundle,'skill_file',None):expected['skill_files']=[deepcopy(self.bundle.skill_file)]
        if getattr(self.desk.args,'mode','annual')=='quarterly':
            expected['reporting_mode']='quarterly'
            expected['period_policy']='Use the selected 10-Q for XBRL facts and the latest Item 2.02 8-K Exhibit 99.1 as a separate earnings-release lane when one is available. Keep periods, sources, units and definitions separate; do not mix release values into 10-Q XBRL records. Current/prior are comparable quarters; ytd_current/ytd_prior are separate year-to-date intervals. Never call these annual results or annualize them. Business and MD&A are from the actual selected 10-Q. Do not describe 10-Q quarter data as the latest results when a later earnings release exists.'
        if role in (RESEARCH, FINANCIAL):
            expected['format_rules'] = [
                'Return every requested part exactly once with nonempty supported claims. Never resolve an issue by emptying a section.',
                'Write one short sentence with one proposition per claim. Put related but distinct facts in separate claims, each with its own exact source evidence.',
                'Keep claim.text free of numeric literals. Python renders numerical values with their source, unit, period and calculation; numeric source details belong in exact evidence quotes or metric IDs. This includes SEC form names: write "annual report", "quarterly report" or "earnings release", not 10-K, 10-Q or 8-K.',
                'Copy the shortest contiguous excerpt of the assigned record.quote that supports the claim. Keep each fact’s description, period and units. For qualitative claims select excerpts without unrelated financial values, product versions or statutory identifiers.',
                'Pair each source_id with the literal quote from that same record. Use distinct evidence objects for separate records.',
                'State a quarter or other time window only when the cited excerpt or its saved period evidence establishes that window. A filing date alone does not establish the period of prose in a filing.',
                'Direct quotes must be exact contiguous source excerpts, with no inserted ellipses. Quote the full source sentence when values are paired by year; retain all paired years and values and the governing unit evidence.',
                'Never write "..." or "\u2026" in a quote. Never skip or change words, even without an ellipsis. To use two parts of a line, quote the whole contiguous text between them, or make two claims with one excerpt each.',
                'Preserve valid claims and fix only the identified defects; do not discard the analysis.']
            if role == RESEARCH:
                expected['format_rules'].append(
                    'In every assigned section, include a separate claim beginning with Insight: '
                    'and cite the evidence for it. Connect a specific filing-supported driver '
                    'to an observable business consequence only when the source states that '
                    'link. Do not infer that an initiative caused revenue or ARR growth. If '
                    'the cause is not established, state that it is unconfirmed and name a '
                    'reported metric and direction that would test the implication. Use the '
                    'exact source_id and a contiguous excerpt from the same record. If a '
                    'requested claim lacks a matching quote, replace it with a supported claim. '
                    'Return empty metric_ids and calculation_ids. Use a short literal '
                    'excerpt from the assigned evidence record. For qualitative claims, '
                    'choose an excerpt without unrelated KPI amounts or footnote markers.'
                )
            if role == FINANCIAL:
                expected['format_rules'].append(
                    'In Valuation Insights, include a cited claim beginning with Insight: '
                    'that names a filing-supported driver, connects it to an observed '
                    'result or a clearly labeled possible consequence, and names a '
                    'specific future filing metric and direction that would change '
                    'the view. Cite the exact source for the driver and the saved '
                    'metric for any observed result. Do not infer causation from '
                    'growth alone. Keep claim text free of digits. '
                    'Use only metrics whose saved value is available. If free cash flow '
                    'or another downstream metric is unavailable, do not claim that a '
                    'driver improved, caused, or may improve it. Instead anchor the '
                    'Insight to an available metric and its observed direction; if no '
                    'compatible metric is available, state the evidence limitation and '
                    'do not imply a favorable or unfavorable effect. '
                    'Name the reported metric (for example revenue growth, operating '
                    'margin, or research and development expense relative to revenue) '
                    'and a direction (rises, falls, speeds up, slows down). A phrase '
                    'such as "continued investment" or "future quarters" is not a '
                    'metric. Describe the expected effect in words; the Desk renders '
                    'any value. Use this shape: "Insight: <driver from the cited text> '
                    'may <effect on a cited saved metric>; if <named reported metric> '
                    '<direction> in the next filing, the view would <strengthen or '
                    'weaken>."'
                )
                expected['format_rules'].extend([
                    'claim.text must contain NO digits, including dates, years, amounts, percentages, or numbered labels. Put them only in evidence.quote and selected metric_ids.',
                    ('Explain quarter and separately labeled year-to-date performance, peers and definitions in words; no annualization. Python renders all numerical metrics and arithmetic.' if getattr(self.desk.args,'mode','annual')=='quarterly' else 'Explain annual performance, quarter, peers and definitions in words; Python renders all numerical metrics and arithmetic.'),
                    'Every cited ratio with a value must appear in that claim.calculation_ids. Cite an unavailable ratio only to explain why it is unavailable, with the exact supplied quotation and no calculation.'])
                expected['format_rules'].append(
                    'The Desk renders the required statement inventory from saved evidence. '
                    'Use metric_ids to select analytical metrics and cite all required quarter metrics in the claims.')
                expected['required_quarter_metric_ids']=self.bundle.required_quarter_metrics
                if getattr(self.desk.args,'mode','annual')=='quarterly':
                    expected['required_quarter_sources']={key:deepcopy(self.bundle.sources[key]) for key in self.bundle.required_quarter_metrics}
                    expected['unavailable_metrics']={key:deepcopy(row) for key,row in self.bundle.sources.items() if row.get('kind')=='ratio' and row.get('value') is None}
                    expected['format_rules'].append('Use required_quarter_sources IDs for quarter citations. Copy their quotes exactly. For unavailable_metrics, state unavailable and copy the saved quote literally; do not derive P/E from quarterly EPS or change hyphens.')
                expected['format_rules'].append('Cite every required quarter metric in the Valuation Insights claims: latest total revenue, comparable prior-year quarter total revenue, Python quarter growth, and GAAP diluted EPS. Keep these separate from annual facts. Peer operating margins and EPS alone cannot support a peer P/E comparison.')
        if feedback and role in self.outputs:
            expected['previous_draft_to_repair'] = deepcopy(self.outputs[role])
        packet = {'task': task, 'context': context, 'expected_output': expected}
        if role == FINANCIAL and feedback and role in self.outputs:
            packet = compact_repair_packet(packet)
        return packet

    def analyst(self, role, titles=None, feedback=None):
        titles = titles or [part for part in PARTS if OWNERS[part] == role]
        schema = ADVISOR_SCHEMA if role == ADVISOR else analyst_schema(titles)
        if role == RESEARCH:
            schema['properties']['metric_ids']['maxItems'] = 0
            claim = schema['properties']['parts']['items']['properties']['claims']['items']
            claim['properties']['calculation_ids']['maxItems'] = 0
        output = self.calls.call(role, self.packet(role, titles, feedback), schema,
                                 calculator=self.bundle.calculator if role == FINANCIAL else None)
        if role in (RESEARCH, FINANCIAL):
            restorations=[]
            allowed = {key for group in self.plan[role]['context'] for key in self.bundle.groups[group]}
            for part in output.get('parts', []):
                for claim in part.get('claims', []):
                    for citation in claim.get('evidence', []):
                        key=citation['source_id'];quote=citation['quote']
                        record = self.bundle.sources.get(key, {})
                        original = record.get('quote', '')
                        if key not in allowed or not quote.strip() or not original or direct_quote_matches(quote, original):
                            continue
                        span = quote_token_span(original, quote, 0, len(quote))
                        reason = None
                        if span:
                            literal = original[slice(*span)]
                        else:
                            # Only the closing punctuation differs: use the saved punctuation.
                            literal = align_edge_punctuation(original, quote)
                            reason = 'trailing_punctuation_aligned_to_source'
                            if not literal:
                                # An ellipsis, or a few dropped words, can still be traced to saved text.
                                # Python rebuilds literal text, and refuses it if it would add a number.
                                literal = expand_ellipsis_quote(original, quote)
                                reason = 'ellipsis_expanded_to_contiguous_source_text'
                            if not literal:
                                literal = snap_quote_to_sentences(original, quote)
                                reason = 'quote_snapped_to_source_sentences'
                            literal = literal or quote
                        if direct_quote_matches(literal, original):
                            citation['quote'] = literal
                            restoration = {'source_id': key, 'submitted_quote': quote, 'saved_literal': literal}
                            if reason and literal != quote:
                                restoration['reason'] = reason
                            restorations.append(restoration)
                        elif record.get('kind') == 'line' and len(quote.strip()) >= 24:
                            matches = [
                                candidate for candidate, row in self.bundle.sources.items()
                                if candidate in allowed and row.get('kind') == 'line'
                                and row.get('document') == record['document']
                                and row.get('filing') == record['filing']
                                and direct_quote_matches(quote, row['quote'])
                            ]
                            if len(matches) == 1:
                                citation['source_id'] = matches[0]
                                restorations.append({'source_id': matches[0], 'submitted_source_id': key,
                                                     'submitted_quote': quote, 'saved_literal': quote})
            merged=[];positions={};merge_log=[]
            for part in output.get('parts',[]):
                title=part.get('title')
                if title not in positions:
                    positions[title]=len(merged);merged.append(deepcopy(part));continue
                prior=merged[positions[title]]
                prior.setdefault('claims',[]).extend(deepcopy(part.get('claims',[])))
                merge_log.append({'title':title,'claims_added':len(part.get('claims',[]))})
            if merge_log:
                output['parts']=merged
                save_json(self.desk.folder()/'duplicate_part_consolidations.json',
                          {'role':role,'consolidations':merge_log,'claims_preserved':True})
            if restorations:
                suffix='repair' if feedback else 'initial'
                save_json(self.desk.folder()/f"{role.lower().replace(' ','_')}_literal_quotes_{suffix}.json",
                          {'restorations':restorations})
        if role == FINANCIAL:
            if getattr(self.desk.args,'mode','annual')=='quarterly':
                from quarterly_mode import canonicalize_quarter_citations
                changes=canonicalize_quarter_citations(output,self.bundle.sources,self.bundle.required_quarter_metrics)
                if changes:
                    suffix='repair' if feedback else 'initial'
                    save_json(self.desk.folder()/f'financial_analyst_quarter_aliases_{suffix}.json',{'changes':changes})
            withheld=[]
            for part in output.get('parts',[]):
                withheld.extend(c for c in part['claims'] if not peer_pe_supported(c,self.bundle.sources))
                part['claims']=[c for c in part['claims'] if peer_pe_supported(c,self.bundle.sources)]
            if withheld:
                suffix='repair' if feedback else 'initial'
                save_json(self.desk.folder()/f'financial_analyst_peer_pe_withheld_{suffix}.json',
                          {'reason':'No cited saved prices and Python annual P/E results for subject and peers.',
                           'claims':withheld})
            # The statement table is a code-owned inventory. The Advisor still sees
            # only metrics selected or cited by the Financial Analyst.
            output['statement_metrics'] = {
                key: deepcopy(self.bundle.sources[key])
                for key in self.bundle.required_metrics
                if key in allowed and key not in self.bundle.required_quarter_metrics
            }
            # A model may select IDs, but only Python supplies their numbers and provenance.
            output['metrics'] = {key: deepcopy(self.bundle.sources[key]) for key in output.get('metric_ids', [])
                                 if key in self.bundle.sources and self.bundle.sources[key]['kind'] in {'fact', 'quarter_fact', 'ratio', 'price', 'missing'}}
            for part in output.get('parts', []):
                for claim in part['claims']:
                    if not check_claim(claim, self.bundle.sources, allowed, role):
                        for citation in claim['evidence']:
                            key = citation['source_id']
                            if key in self.bundle.required_quarter_metrics:
                                output['metrics'][key] = deepcopy(self.bundle.sources[key])
                    for key in claim.get('calculation_ids', []):
                        if key in self.bundle.sources and self.bundle.sources[key]['kind'] == 'ratio':
                            output['metrics'][key] = deepcopy(self.bundle.sources[key])
        if feedback and role != ADVISOR:
            previous = self.outputs[role]
            output['parts'] = ([p for p in previous.get('parts', []) if p['title'] not in titles]
                               + [p for p in output.get('parts', []) if p['title'] in titles])
        self.outputs[role] = output
        save_json(self.desk.folder() / f"{role.lower().replace(' ', '_')}.json", output)

    def validation(self):
        issues = {part: [] for part in PARTS}
        for role in (RESEARCH, FINANCIAL):
            output = self.outputs[role]
            allowed = {key for group in self.plan[role]['context'] for key in self.bundle.groups[group]}
            # Extra results are dispatched through this role's calculator only.
            if role == FINANCIAL:
                allowed.update(self.bundle.groups['ratios'])
            for title in [p for p in PARTS if OWNERS[p] == role]:
                matching = [p for p in output.get('parts', []) if p['title'] == title]
                if len(matching) != 1 or not part_claims(output, title):
                    issues[title].append('Part must appear exactly once and contain supported claims.')
                for claim in part_claims(output, title):
                    issues[title].extend(check_claim(claim, self.bundle.sources, allowed, role))
            if role == RESEARCH and output.get('metric_ids'):
                issues[PARTS[0]].append('Research must not introduce metric IDs.')
            if role == FINANCIAL:
                missing = (set(self.bundle.required_metrics) - set(output.get('metrics', {}))
                           - set(output.get('statement_metrics', {})))
                if missing:
                    issues[PARTS[2]].append('Missing required facts/ratios: ' + ', '.join(sorted(missing)))
                cited={e.get('source_id') for claim in part_claims(output,PARTS[2]) for e in claim.get('evidence',[])}
                missing_quarter=set(self.bundle.required_quarter_metrics)-cited
                if missing_quarter:
                    issues[PARTS[2]].append('Missing quarterly analysis citations: '+', '.join(sorted(missing_quarter)))
                unavailable=[key for key in self.bundle.required_quarter_metrics if self.bundle.sources[key].get('value') is None]
                if unavailable:
                    issues[PARTS[2]].append('Quarter evidence unavailable; no annual substitution: '+', '.join(unavailable))
        advisor = self.outputs[ADVISOR]
        metrics = self.outputs[FINANCIAL].get('metrics', {})
        metric = metrics.get(advisor.get('deciding_metric_id'))
        if not metric or metric.get('value') is None:
            issues[PARTS[4]].append('Deciding number must be an available Financial Analyst metric.')
        if advisor.get('recommendation') not in {'Buy', 'Hold', 'Sell'}:
            issues[PARTS[4]].append('Recommendation must be Buy, Hold or Sell.')
        for field in ('thesis', 'rationale'):
            if not advisor.get(field, '').strip() or re.search(r'\d', advisor.get(field, '')):
                issues[PARTS[4]].append(f'Advisor {field} must be nonempty and contain no new numerical literals.')
        return issues

    def review(self, final=False):
        code_issues = self.validation()
        response = self.calls.call(MANAGER, {'task': 'Final review after one revision pass.' if final else
                     'Check all five parts; return each failing part to its owning role once.',
                     'context': {'role_outputs': self.outputs, 'code_validation': code_issues, 'part_owners': OWNERS},
                     'expected_output': {'checks': PARTS, 'requirement': 'One check per part; do not override code errors.',
                                         'review_rules': MANAGER_REVIEW_RULES}}, REVIEW_SCHEMA)
        checks = response.get('checks', [])
        findings = {part: list(messages) for part, messages in code_issues.items()}
        for part in PARTS:
            entries = [c for c in checks if c['part'] == part]
            if len(entries) != 1:
                findings[part].append('Manager did not return exactly one review check for this part.')
            elif not entries[0]['passed'] or entries[0]['issues']:
                findings[part].extend(entries[0]['issues'] or ['Manager marked this part inconsistent.'])
        save_json(self.desk.folder() / ('review_final.json' if final else 'review_initial.json'), findings)
        return findings

    def run(self):
        self.plan = self.calls.call(MANAGER, {'task': 'Allocate the four-role workflow using only this catalogue. '
                    'Use every permitted source group for its role. Do not add facts to tasks.',
                    'context': {'catalogue': CATALOGUE, 'part_owners': OWNERS},
                    'expected_output': {'assignments': list(CATALOGUE), 'context': 'IDs only; coordinator expands them.'}}, PLAN_SCHEMA)
        for role, ids in CATALOGUE.items():
            if set(self.plan[role]['context']) != set(ids):
                raise RuntimeError(f'Strategy Manager returned an invalid source allocation for {role}.')
        for role in (RESEARCH, FINANCIAL, ADVISOR):
            self.analyst(role)
        findings = self.review()
        upstream_changed = False
        for role in (RESEARCH, FINANCIAL):
            failing = [part for part in PARTS if OWNERS[part] == role and findings[part]]
            if failing:
                self.analyst(role, failing, {part: findings[part] for part in failing})
                upstream_changed = True
        if findings[PARTS[4]] or upstream_changed:
            feedback = {PARTS[4]: findings[PARTS[4]] or ['Analyst outputs changed; reassess the thesis and deciding number.']}
            self.analyst(ADVISOR, [PARTS[4]], feedback)
        final = self.review(final=True) if any(findings.values()) or upstream_changed else findings
        save_json(self.desk.folder() / 'review_final.json', final)
        save_json(self.desk.folder() / 'role_sources.json', self.bundle.sources)
        return self.compile(final)

    def compile(self, findings):
        selections = self.desk.selections()
        filings = {f"{form} {row['accessionNumber']}" for form, row in selections.items()}
        filings.add(f"Exhibit 99.1 {selections['8-K']['accessionNumber']}")
        for document in self.bundle.additional_documents:
            filings.add(document['document'] + ' ' + document['filing'])
        # Include annual/peer fact filings as well as the selected text documents.
        for record in self.bundle.sources.values():
            if record['kind'] == 'fact':
                filings.add(record['filing'])
        lines = ['Filings read: ' + '; '.join(sorted(filings)), 'Run time: ' + self.desk.stamp, '',
                 '# Equity Research Report', '', 'Review status: ' +
                 ('DRAFT — unresolved issues are listed below.' if any(findings.values()) else 'Passed manager and code checks.'), '']
        for title in PARTS:
            lines.extend(['## ' + title, ''])
            if findings[title]:
                lines.extend(['**Unresolved review issues:** ' + ' '.join(findings[title]), ''])
            role = OWNERS[title]
            if role == ADVISOR:
                advisor = self.outputs[ADVISOR]
                if any(findings.values()) or any(self.validation().values()):
                    lines.extend(['Recommendation withheld because upstream evidence or the recommendation did not pass all checks.', ''])
                    continue
                metric = self.outputs[FINANCIAL]['metrics'][advisor['deciding_metric_id']]
                lines.extend([f"**{advisor['recommendation']}**", '', advisor['thesis'], '',
                              '**Deciding number:** ' + self.render_source(metric), '', advisor['rationale'], ''])
                continue
            allowed = {key for group in self.plan[role]['context'] for key in self.bundle.groups[group]}
            if role == FINANCIAL:
                allowed.update(self.bundle.groups['ratios'])
            for claim in part_claims(self.outputs[role], title):
                if check_claim(claim, self.bundle.sources, allowed, role):
                    lines.extend(['[Unsupported claim withheld; see review files.]', ''])
                    continue
                lines.append(claim['text'])
                for evidence in claim['evidence']:
                    record = self.bundle.sources[evidence['source_id']]
                    lines.append(f"> {evidence['quote']} — {self.citation(record)}")
                for key in claim['calculation_ids']:
                    lines.append('Arithmetic: ' + self.render_source(self.bundle.sources[key]))
                lines.append('')
            if role == FINANCIAL:
                lines.extend(['### Cited facts and calculator results', ''])
                for record in {**self.outputs[FINANCIAL].get('statement_metrics', {}),
                               **self.outputs[FINANCIAL].get('metrics', {})}.values():
                    lines.extend(['- ' + self.render_source(record), ''])
        path = self.desk.folder() / 'report.md'
        path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        print(MANAGER + ' — report compiled', flush=True)
        print(f'Report: {path}', flush=True)
        return path

    @staticmethod
    def citation(record):
        fields = [record['source_id']]
        for key in ('filing', 'tag', 'line', 'period_start', 'period_end','duration','unit','column'):
            if record.get(key) is not None:
                fields.append(f'{key}={record[key]}')
        return '; '.join(fields)

    @classmethod
    def render_source(cls, record):
        display=(record['source_id']+': '+str(record['value'])+' '+record['unit']
                 if record['kind']=='quarter_fact' else record['quote'])
        rendered = display + ' [' + cls.citation(record) + ']'
        if record['kind'] == 'ratio':
            rendered += '; inputs: ' + ' | '.join(cls.render_source(row) for row in record['inputs'])
        return rendered


def run_roles(desk, api_key, model):
    return StrategyManager(desk, api_key, model).run()

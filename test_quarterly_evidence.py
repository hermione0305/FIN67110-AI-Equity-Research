"""Offline regressions for real mixed quarter/year release-table patterns."""
from copy import deepcopy
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from quarterly_evidence import quarter_records,QUARTER_IDS
from research_roles import SourceBundle,FINANCIAL,PARTS,check_claim,peer_pe_supported
from team_runtime import Coordinator,ReportCompiler
from desk_verifier import SavedEvidence,report_numbers
import test_research_roles as fixtures


def release_sample():
    # Saved Step 6 pattern: a 16-week quarter alongside a 52-week year.
    rows={1:'Fourth quarter release',25:'Net income for the fourth quarter was $2.998 billion, $6.75 per diluted share, compared to $2.610 billion, $5.87 per diluted share, last year. Net income for the fiscal year was $9.226 billion, $20.76 per diluted share.',
          41:'CONSOLIDATED STATEMENTS OF INCOME',42:'(dollars in millions, except per share data) (unaudited)',
          44:'| 16 Weeks Ended | | 52 Weeks Ended',
          45:'| August 30, 2026 | | August 31, 2025 | | August 30, 2026 | | August 31, 2025',
          49:'Total revenue | 95,723 | | | 86,156 | | | 303,154 | | | 275,235 |',
          63:'NET INCOME PER COMMON SHARE:',64:'Basic | 6.75 | 5.88 | 20.78 | 18.24',
          65:'Diluted | $ | 6.75 | | | $ | 5.87 | | | $ | 20.76 | | | $ | 18.21 |',
          67:"Shares used in calculation (000's):",69:'Diluted | 444,364 | 444,803 | 444,427 | 444,803'}
    return '\n'.join(rows.get(i,'') for i in range(1,70))


def anchors(text):
    lines=text.splitlines()
    return {'revenue':[{'line':49,'text':lines[48]}], 'diluted_eps':[{'line':25,'text':lines[24]}]}


class QuarterParserTests(unittest.TestCase):
    def parse(self,text=None,matches=None):
        text=text or release_sample()
        return quarter_records(text,matches or anchors(text),'0000000001-26-000003')

    def test_actual_mixed_duration_pattern_uses_quarter_not_annual(self):
        rows=self.parse();a,b,eps,growth=(rows[k] for k in QUARTER_IDS)
        self.assertEqual([a['value'],b['value'],eps['value']],['95723','86156','6.75'])
        self.assertEqual(growth['value'],'11.104276')
        self.assertEqual(growth['arithmetic'],'(95723 / 86156 - 1) * 100 = 11.104276')
        self.assertEqual(a['duration'],'16 weeks');self.assertEqual(b['duration'],'16 weeks')
        self.assertEqual((a['period_start'],a['period_end']),('2026-05-11','2026-08-30'))
        self.assertEqual((b['period_start'],b['period_end']),('2025-05-12','2025-08-31'))
        self.assertEqual(a['unit'],'USD millions');self.assertEqual(eps['unit'],'USD/share')
        self.assertEqual([a['line'],b['line'],eps['line']],[49,49,65])
        self.assertEqual([s['line'] for s in a['period_evidence']],[41,42,44,45])
        self.assertIn(25,[s['line'] for s in eps['period_evidence']])
        self.assertEqual([i['value'] for i in growth['inputs']],['95723','86156'])

    def test_annual_first_column_is_not_mistaken_for_quarter(self):
        text=release_sample().replace('16 Weeks Ended | | 52 Weeks Ended','52 Weeks Ended | | 16 Weeks Ended')
        text=text.replace('95,723 | | | 86,156 | | | 303,154 | | | 275,235','303,154 | | | 275,235 | | | 95,723 | | | 86,156')
        text=text.replace('6.75 | | | $ | 5.87 | | | $ | 20.76 | | | $ | 18.21','20.76 | | | $ | 18.21 | | | $ | 6.75 | | | $ | 5.87')
        rows=self.parse(text)
        self.assertEqual(rows[QUARTER_IDS[0]]['value'],'95723')
        self.assertEqual(rows[QUARTER_IDS[0]]['column'],2)
        self.assertEqual(rows[QUARTER_IDS[2]]['value'],'6.75')

    def test_split_date_and_year_headers_support_prior_year_first(self):
        text = '\n'.join([
            'Consolidated Statements of Operations',
            '(in millions, except per share data)',
            '| Three Months Ended September 30, | Nine Months Ended September 30,',
            '| 2025 | 2026 | 2025 | 2026',
            'Total net sales | 100 | 120 | 280 | 340',
            'Diluted earnings per share | 1.50 | 1.60 | 4.50 | 4.80',
            'Weighted-average shares used in computation of earnings per share:',
            'Diluted | 80 | 75 | 80 | 75',
        ])
        from equity_desk import release_lines
        from period_binding import PeriodResolver
        rows = self.parse(text, release_lines(text))
        current, prior, eps, growth = (rows[key] for key in QUARTER_IDS)
        self.assertEqual([(row['value'], row['column'], row['period_end']) for row in (current, prior, eps)],
                         [('120', 1, '2026-09-30'), ('100', 0, '2025-09-30'), ('1.6', 1, '2026-09-30')])
        self.assertEqual(growth['value'], '20')
        binding = PeriodResolver({'release': text}).bind('release', 5, '120', column=1)
        self.assertEqual((binding['period_end'], binding['duration']), ('2026-09-30', '3 months'))

    def test_ambiguous_missing_and_adjusted_evidence_has_no_annual_fallback(self):
        for text in [release_sample().replace('16 Weeks Ended','52 Weeks Ended'),
                     release_sample().replace('Total revenue |','Net sales |'),
                     release_sample().replace('CONSOLIDATED STATEMENTS OF INCOME','ADJUSTED CONSOLIDATED STATEMENTS OF INCOME'),
                     release_sample().replace('August 31, 2025','August 1, 2026')]:
            with self.subTest(text=text[:30]):
                rows=self.parse(text)
                self.assertTrue(all(r['value'] is None for r in rows.values()))
                self.assertTrue(all('unavailable' in r['quote'] for r in rows.values()))

    def test_unlabeled_revenue_subtotal_and_per_share_section(self):
        from equity_desk import release_lines
        text = '\n'.join([
            'Condensed Consolidated Statements of Operations',
            '(Amounts in thousands, except per share data and percentages)',
            '| Three Months Ended October 31, | Year Ended October 31,',
            '| 2026 | 2025 | 2026 | 2025',
            'Revenues: | | | |',
            'Home sales | 90 | 80 | 330 | 300',
            'Land sales and other | 10 | 5 | 30 | 20',
            '| 100 | 85 | 360 | 320',
            'Per share: | | | |',
            'Basic earnings | 2.10 | 1.90 | 7.40 | 7.10',
            'Diluted earnings | 2.00 | 1.80 | 7.20 | 6.90',
            'Weighted-average number of shares: | | | |',
            'Diluted | 50 | 46 | 49 | 46',
            'Supplemental Data',
            'Revenues | 123 | 456 | 789 | 321',
        ])
        current, prior, eps, growth = self.parse(text, release_lines(text)).values()
        self.assertEqual([row['value'] for row in (current, prior, eps, growth)],
                         ['100', '85', '2', '17.647059'])
        self.assertEqual([e['line'] for e in current['period_evidence'][-3:]], [5, 6, 7])
        from period_binding import PeriodResolver
        resolver = PeriodResolver({'release':text})
        for value, column, end, duration in ((100,0,'2026-10-31','3 months'),
                                              (85,1,'2025-10-31','3 months'),
                                              (360,2,'2026-10-31','12 months')):
            binding = resolver.bind('release',8,value,column=column)
            self.assertEqual((binding['period_end'],binding['duration']),(end,duration))
        mismatched = text.replace('| 100 | 85 |', '| 101 | 85 |')
        self.assertTrue(all(row['value'] is None for row in self.parse(mismatched, release_lines(mismatched)).values()))

    def test_forged_step_six_anchor_is_rejected(self):
        matches=anchors(release_sample());matches['revenue'][0]['text']='Total revenue | 999 | 888'
        self.assertIsNone(self.parse(matches=matches)[QUARTER_IDS[0]]['value'])

    def test_annual_eps_in_narrative_is_not_quarter_confirmation(self):
        text=release_sample().replace('Diluted | $ | 6.75','Diluted | $ | 20.76')
        rows=self.parse(text)
        self.assertIsNone(rows[QUARTER_IDS[2]]['value'])
        self.assertEqual(rows[QUARTER_IDS[0]]['value'],'95723')

    def test_zero_prior_revenue_does_not_produce_growth(self):
        rows=self.parse(release_sample().replace('86,156 |','0 |'))
        self.assertEqual(rows[QUARTER_IDS[1]]['value'],'0')
        self.assertIsNone(rows[QUARTER_IDS[3]]['value'])

    def test_quarter_evidence_is_usable_by_existing_code_verifier(self):
        from equity_desk import save_json
        from team_runtime import ReportCompiler
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder);text=release_sample();rows=self.parse(text)
            (p/'earnings_release_99_1.txt').write_text(text)
            save_json(p/'verification_facts.json',{'documents':{'earnings_release_99_1':'0000000001-26-000003'}})
            bundle=SimpleNamespace(sources=rows,required_quarter_metrics=list(QUARTER_IDS))
            compiler=ReportCompiler(SimpleNamespace(bundle=bundle))
            rendered='\n'.join(compiler.metric(r) for r in rows.values())
            entries=report_numbers(rendered)
            self.assertEqual(len(entries),4)
            evidence=SavedEvidence(p)
            self.assertTrue(all(evidence.code_check(e)[0]=='correct' for e in entries))
            self.assertIn('duration=16 weeks',rendered)
            self.assertIn('period=2025-08-31',rendered)
            self.assertIn('earnings_release_99_1:L42',rendered)


class FinancialCoverageTests(unittest.TestCase):
    setUp=fixtures.RoleTests.setUp
    tearDown=fixtures.RoleTests.tearDown

    class InsightCalls(fixtures.FakeCalls):
        def call(self, role, packet, schema, calculator=None):
            output = super().call(role, packet, schema, calculator)
            if role == FINANCIAL:
                output['parts'][0]['claims'][-1]['text'] = (
                    'Insight: Compare like-for-like quarter revenue to assess demand.')
            return output

    def coordinator(self):
        bundle=SourceBundle(self.desk);calls=self.InsightCalls()
        c=Coordinator(self.desk,bundle,calls,[])
        for role in fixtures.CATALOGUE: c.visit(role)
        return c,calls

    def test_quarter_is_required_in_packet_metrics_and_claim_citations(self):
        c,calls=self.coordinator();packet=next(p for role,p in calls.requests if role==FINANCIAL)
        self.assertEqual(packet['expected_output']['required_quarter_metric_ids'],list(QUARTER_IDS))
        self.assertFalse(c.validation()[PARTS[2]])
        output=c.outputs[FINANCIAL];output['parts'][0]['claims']=output['parts'][0]['claims'][:1]
        self.assertTrue(any('quarterly analysis citations' in i for i in c.validation()[PARTS[2]]))
        del output['metrics'][QUARTER_IDS[0]]
        self.assertTrue(any('Missing required facts' in i for i in c.validation()[PARTS[2]]))

    def test_code_supplies_statement_inventory_when_model_omits_ids(self):
        class SparseCalls(self.InsightCalls):
            def call(self, role, packet, schema, calculator=None):
                output = super().call(role, packet, schema, calculator)
                if role == FINANCIAL:
                    output['metric_ids'] = []
                return output

        c = Coordinator(self.desk, SourceBundle(self.desk), SparseCalls(), [])
        for role in fixtures.CATALOGUE:
            c.visit(role)
        output = c.outputs[FINANCIAL]
        capex = 'fact:subject:capex:current'
        self.assertIn(capex, output['statement_metrics'])
        self.assertNotIn(capex, output['metrics'])
        advisor_packet = c.packet(fixtures.ADVISOR)
        self.assertNotIn('statement_metrics', advisor_packet['context']['financial_analyst'])
        self.assertFalse(c.validation()[PARTS[2]])
        with contextlib.redirect_stdout(io.StringIO()):
            report = ReportCompiler(c).compile(c.validation())
        self.assertIn('capex =', Path(report).read_text())

    def test_report_has_quarter_block_with_dates_units_and_growth(self):
        c,_=self.coordinator()
        with contextlib.redirect_stdout(io.StringIO()): report=ReportCompiler(c).compile(c.validation())
        text=Path(report).read_text();quarter=text.split('### Latest-quarter results',1)[1].split('### Statement facts',1)[0]
        for label in ['Latest-quarter total revenue','Comparable prior-year quarter total revenue',
                      'Latest-quarter GAAP diluted EPS','quarter_revenue_growth_pct','USD millions','USD/share',
                      'duration=3 months','period=2025-12-31','period=2024-12-31']:
            self.assertIn(label,quarter)
        self.assertTrue((self.folder/'quarterly_facts.json').exists())

    def test_unsupported_saved_style_peer_pe_assertion_is_withheld(self):
        c,_=self.coordinator();claim=deepcopy(c.outputs[FINANCIAL]['parts'][0]['claims'][0])
        text='Revenue increased, with a high price to earnings multiple relative to peers.'
        claim['text']=text;c.outputs[FINANCIAL]['parts'][0]['claims'].append(claim)
        self.assertFalse(peer_pe_supported(claim,c.bundle.sources))
        self.assertTrue(any('Peer P/E comparison' in i for i in c.validation()[PARTS[2]]))
        with contextlib.redirect_stdout(io.StringIO()): report=ReportCompiler(c).compile(c.validation())
        self.assertNotIn(text,Path(report).read_text())
        self.assertIn('peer P/E comparison withheld',Path(report).read_text())

    def test_peer_eps_and_margins_alone_do_not_support_pe_comparison(self):
        c,_=self.coordinator()
        for text in ['P/E is high compared with peers.','The price\u2011to\u2011earnings multiple is low relative to competitors.']:
            self.assertFalse(peer_pe_supported({'text':text,'evidence':[]},c.bundle.sources))
        self.assertTrue(peer_pe_supported({'text':'Peer P/E is unavailable.','evidence':[]},c.bundle.sources))

    def test_bad_pe_claim_is_removed_before_advisor_and_audited(self):
        text='P/E is high relative to peers.'
        class BadPeerPE(self.InsightCalls):
            def call(self,role,packet,schema,calculator=None):
                output=super().call(role,packet,schema,calculator)
                if role==FINANCIAL: output['parts'][0]['claims'][0]['text']=text
                return output
        calls=BadPeerPE();c=Coordinator(self.desk,SourceBundle(self.desk),calls,[])
        for role in fixtures.CATALOGUE: c.visit(role)
        advisor=next(p for role,p in calls.requests if role==fixtures.ADVISOR)
        self.assertNotIn(text,json.dumps(advisor))
        self.assertTrue((self.folder/'financial_analyst_peer_pe_withheld_initial.json').exists())
        self.assertFalse(c.validation()[PARTS[2]])

    def test_comparison_requires_cited_peers_with_prices_and_annual_eps(self):
        c,_=self.coordinator();sources=c.bundle.sources
        subject=sources['ratio:subject:price_to_earnings']
        peer=deepcopy(subject);peer['source_id']='ratio:peer:price_to_earnings'
        sources[peer['source_id']]=peer
        claim={'text':'Peer P/E values are compared on the cited basis.','evidence':[
            {'source_id':subject['source_id'],'quote':subject['quote']},
            {'source_id':peer['source_id'],'quote':peer['quote']}]}
        self.assertFalse(peer_pe_supported(claim,sources)) # Reusing subject inputs is not peer evidence.
        for operand in peer['inputs']:
            if operand['kind']=='fact': operand['source_id']=operand['source_id'].replace('fact:subject:','fact:peer:')
            if operand['kind']=='price': operand.update(entity='peer',source_id='input:peer:price')
        self.assertTrue(peer_pe_supported(claim,sources))
        peer['inputs']=[i for i in peer['inputs'] if i['kind']!='price']
        self.assertFalse(peer_pe_supported(claim,sources))

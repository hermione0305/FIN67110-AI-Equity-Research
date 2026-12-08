"""Deterministic regressions from the saved Lab 09 quarter. No SEC/model calls."""
import json,tempfile,unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from quarterly_mode import canonicalize_quarter_citations
from quarterly_evidence import QUARTER_IDS
from desk_verifier import PERIOD_LABELS,SavedEvidence,report_numbers,visible_number_contexts
from research_roles import FINANCIAL,check_claim
from team_runtime import ReportCompiler
from equity_desk import calculate

class SavedQuarterTests(unittest.TestCase):
 def setUp(self):
  self.data=json.loads((Path(__file__).parent/'test_fixtures/lab09_quarterly_saved.json').read_text())
  self.tmp=tempfile.TemporaryDirectory();self.folder=Path(self.tmp.name)
  rows=self.data['source_lines'];lines=['']*max(map(int,rows))
  for n,t in rows.items():lines[int(n)-1]=t
  self.text='\n'.join(lines)+'\n';(self.folder/'10-Q.txt').write_text(self.text)
  (self.folder/'facts.json').write_text(json.dumps(self.data['facts']))
  (self.folder/'verification_facts.json').write_text(json.dumps({'documents':{'10-Q':self.data['facts']['selected_filing']['accessionNumber']}}))
  self.sources=deepcopy(self.data['sources'])
  self.bundle=SimpleNamespace(desk=SimpleNamespace(folder=lambda:self.folder),sources=self.sources,required_quarter_metrics=list(QUARTER_IDS),entities={'subject':self.data['facts']})
 def tearDown(self):self.tmp.cleanup()
 def compiler(self):return ReportCompiler(SimpleNamespace(bundle=self.bundle))
 def test_saved_fact_aliases_become_required_quarter_citations_without_changing_evidence(self):
  output=deepcopy(self.data['analyst_output']);quotes=[e['quote'] for c in output['parts'][0]['claims'] for e in c['evidence']]
  changes=canonicalize_quarter_citations(output,self.sources,QUARTER_IDS)
  self.assertEqual(len(changes),3)
  cited={e['source_id'] for c in output['parts'][0]['claims'] for e in c['evidence']}
  self.assertTrue(set(QUARTER_IDS)<=cited)
  self.assertEqual(quotes,[e['quote'] for c in output['parts'][0]['claims'] for e in c['evidence']])
  self.assertEqual(check_claim(output['parts'][0]['claims'][0],self.sources,set(self.sources),FINANCIAL),[])
 def test_wrong_period_or_altered_quote_is_not_canonicalized_or_passed(self):
  for defect in ('period','unit','accession','value','quote'):
   output=deepcopy(self.data['analyst_output']);sources=deepcopy(self.sources)
   if defect=='period':sources['quarter:subject:revenue:current']['period_start']='2026-01-01'
   elif defect=='unit':sources['quarter:subject:revenue:current']['unit']='USD millions'
   elif defect=='accession':sources['quarter:subject:revenue:current']['filing']='other-accession'
   elif defect=='value':sources['quarter:subject:revenue:current']['value']=1
   else:output['parts'][0]['claims'][0]['evidence'][0]['quote']='quarter current: revenue = 1 USD'
   canonicalize_quarter_citations(output,sources,QUARTER_IDS)
   self.assertEqual(output['parts'][0]['claims'][0]['evidence'][0]['source_id'],'fact:subject:revenue:current')
   if defect=='quote':self.assertTrue(check_claim(output['parts'][0]['claims'][0],sources,set(sources),FINANCIAL))
 def test_three_saved_quarter_metrics_render_with_exact_tags_accessions_and_periods(self):
  expected=[(QUARTER_IDS[0],'92279000000','2026-07-01','2026-09-30'),(QUARTER_IDS[1],'77673000000','2025-07-01','2025-09-30'),(QUARTER_IDS[2],'4.92','2026-07-01','2026-09-30')]
  evidence=SavedEvidence(self.folder)
  for key,value,start,end in expected:
   rendered=self.compiler().metric(self.sources[key]);entry=report_numbers(rendered)[0]
   self.assertEqual(entry['value'],value);self.assertEqual(entry['source']['period_start'],start);self.assertEqual(entry['source']['period_end'],end)
   self.assertEqual(evidence.code_check(entry)[0],'correct');self.assertIn(self.data['facts']['selected_filing']['accessionNumber'],rendered)
  growth=report_numbers(self.compiler().metric(self.sources[QUARTER_IDS[3]]))[0]
  self.assertEqual(evidence.code_check(growth)[0],'correct')
 def test_pe_unavailable_with_price_and_exact_unavailable_quote_still_required(self):
  self.assertIsNone(calculate(self.data['facts'],600)['price_to_earnings']['value'])
  record=self.sources['ratio:subject:price_to_earnings'];rendered=self.compiler().metric(record)
  self.assertIn('unavailable',rendered);self.assertIn('not annual or trailing-twelve-month EPS',rendered);self.assertEqual(report_numbers(rendered),[])
  claim=deepcopy(self.data['analyst_output']['parts'][0]['claims'][1])
  self.assertTrue(check_claim(claim,self.sources,set(self.sources),FINANCIAL))
  claim['evidence'][0]['quote']=record['quote']
  self.assertEqual(check_claim(claim,self.sources,set(self.sources),FINANCIAL),[])
 def test_available_pe_visible_claim_names_annual_eps_period_and_definition(self):
  record={'source_id':'ratio:subject:price_to_earnings','kind':'ratio','value':'10.7',
          'inputs':[{'name':'a','value':'13.49','kind':'fact','source_id':'fact:subject:eps',
                     'tag':'us-gaap:EarningsPerShareDiluted','period_start':'2024-11-01',
                     'period_end':'2025-10-31','filing':'0000794170-25-000112','unit':'USD/shares'},
                    {'name':'b','value':'144.64','kind':'price'}]}
  rendered=self.compiler().metric(record)
  self.assertIn('price / FY2025 GAAP diluted EPS',rendered)
  self.assertIn('annual basis, not TTM',rendered)
  checked=rendered+'\n'+PERIOD_LABELS
  entry=visible_number_contexts(checked,report_numbers(checked))[0]
  self.assertIn('FY2025 GAAP diluted EPS',entry['visible_context'])
 def test_contiguous_quarter_heading_binds_metrics_not_product_identifier(self):
  evidence=SavedEvidence(self.folder)
  for line,value in [(1247,'73'),(1247,'677'),(1249,'30'),(1249,'63.9'),(1251,'48'),(1253,'17')]:
   record={'source_id':f'10-Q:L{line}','kind':'line','document':'10-Q','line':line,'quote':self.text.splitlines()[line-1],'filing':self.data['facts']['selected_filing']['accessionNumber'],'period_end':'2026-09-30'}
   entry=next(e for e in report_numbers(self.compiler().prose(record['quote'],[record],source_quote=True)) if e['value']==value)
   self.assertEqual(entry['source']['period_end'],'2026-09-30');self.assertEqual(entry['source']['duration'],'3 months')
   self.assertIn(1245,[e['line'] for e in entry['source']['period_evidence']]);self.assertEqual(evidence.code_check(entry)[0],'correct')
   bad=deepcopy(entry);bad['source']['period_end']='2025-09-30';self.assertEqual(evidence.code_check(bad)[0],'wrong')
  self.assertEqual(evidence.periods.bind('10-Q',1253,'365')['status'],'unresolved')
 def test_missing_conflicting_quarter_context_and_section_boundary_stay_unsupported(self):
  from period_binding import PeriodResolver
  without_tables='\n'.join('' if t.startswith('Three Months Ended') else t for t in self.text.splitlines())+'\n'
  for text in (without_tables,self.text.replace(self.data['source_lines']['1245'],'Different heading'),self.text.replace(self.data['source_lines']['9'],''),self.text+'For the Quarterly Period Ended September 30, 2025\n'):
   self.assertEqual(PeriodResolver({'10-Q':text}).bind('10-Q',1249,'30')['status'],'unresolved')
  text=self.text+'New Section\n•\nAnother metric increased 30%.\n'
  self.assertEqual(PeriodResolver({'10-Q':text}).bind('10-Q',len(text.splitlines()),'30')['status'],'unresolved')
 def test_actual_financial_adapter_preserves_manager_checks_and_logs_aliases(self):
  from team_runtime import Coordinator
  from research_roles import RESEARCH,ADVISOR,PARTS
  c=object.__new__(Coordinator);c.bundle=self.bundle
  self.bundle.calculator=lambda *args:None
  self.bundle.required_metrics=list(QUARTER_IDS)
  self.bundle.groups={'all':list(self.sources),'ratios':[k for k,r in self.sources.items() if r['kind']=='ratio']}
  c.desk=SimpleNamespace(args=SimpleNamespace(mode='quarterly'),folder=lambda:self.folder)
  c.plan={role:{'context':['all']} for role in (RESEARCH,FINANCIAL)}
  c.outputs={RESEARCH:{'parts':[]},ADVISOR:{'deciding_metric_id':QUARTER_IDS[3]}}
  c.packet=lambda *args:{}
  c.calls=SimpleNamespace(call=lambda *args,**kwargs:deepcopy(self.data['analyst_output']))
  c.analyst(FINANCIAL)
  c.outputs[FINANCIAL]['parts'][0]['claims'][0]['text']='Insight: Use the comparable quarter figures to assess demand.'
  findings=c.validation()[PARTS[2]]
  self.assertFalse(any('Missing quarterly analysis citations' in x for x in findings))
  self.assertFalse(any('quote is absent' in x for x in findings))
  self.assertTrue((self.folder/'financial_analyst_literal_quotes_initial.json').exists())
  self.assertTrue((self.folder/'financial_analyst_quarter_aliases_initial.json').exists())
  # The compiler uses the exact saved unavailable quote, with no arithmetic.
  claim=c.outputs[FINANCIAL]['parts'][0]['claims'][1]
  self.assertEqual(claim['evidence'][0]['quote'],self.sources['ratio:subject:price_to_earnings']['quote'])
  claim['calculation_ids']=[]
  self.assertEqual(c.validation()[PARTS[2]],[])
  claim['evidence'][0]['quote']=claim['evidence'][0]['quote'].replace('no annualization','annualized')
  self.assertTrue(any('quote is absent' in x for x in c.validation()[PARTS[2]]))

 def test_explicit_quarter_claim_matches_heading_and_swapped_year_fails(self):
  record={'source_id':'10-Q:L1249','kind':'line','document':'10-Q','line':1249,'quote':self.data['source_lines']['1249'],'filing':self.data['facts']['selected_filing']['accessionNumber'],'period_end':'2026-09-30'}
  evidence=SavedEvidence(self.folder)
  for year,status in [('2027','correct'),('2026','wrong')]:
   claim='In the first quarter of fiscal year '+year+', cloud revenue increased 30%.'
   entry=next(e for e in report_numbers(self.compiler().prose(claim,[record])) if e['value']=='30')
   self.assertEqual(evidence.code_check(entry)[0],status)
 def test_exact_product_identifier_only_preserves_nearby_financial_numbers(self):
  text='Microsoft 365 revenue was $365 million, up 17% in fiscal 2027. Standalone 365 and 365% remain claims.'
  entries=report_numbers(text)
  self.assertEqual([e['value'] for e in entries],['365','17','2027','365','365'])
  record={'source_id':'10-Q:L1253','kind':'line','document':'10-Q','line':1253,'quote':self.data['source_lines']['1253'],'filing':self.data['facts']['selected_filing']['accessionNumber'],'period_end':'2026-09-30'}
  rendered=self.compiler().prose(record['quote'],[record],source_quote=True)
  self.assertEqual([e['value'] for e in report_numbers(rendered)],['17'])
 def test_narrative_year_and_month_checked_as_events_not_fiscal_amounts(self):
  evidence=SavedEvidence(self.folder)
  for line,value,expected in [(1269,'2019','2019'),(1284,'2026','2026-09')]:
   record={'source_id':f'10-Q:L{line}','kind':'line','document':'10-Q','line':line,'quote':self.data['source_lines'][str(line)],'filing':self.data['facts']['selected_filing']['accessionNumber'],'period_end':'2026-09-30'}
   entries=report_numbers(self.compiler().prose(record['quote'],[record],source_quote=True))
   entry=next(e for e in entries if e['value']==value)
   self.assertEqual(entry['source']['period_binding']['event_date'],expected)
   self.assertIsNone(entry['source']['period_end']);self.assertEqual(evidence.code_check(entry)[0],'correct')
   bad=deepcopy(entry);bad['claim']='Revenue was '+value+' dollars.'
   self.assertNotEqual(evidence.code_check(bad)[0],'correct')
   bad=deepcopy(entry);bad['value']='2018'
   self.assertNotEqual(evidence.code_check(bad)[0],'correct')
 def test_fiscal_year_is_sourced_to_heading_not_suppressed(self):
  record={'source_id':'10-Q:L1249','kind':'line','document':'10-Q','line':1249,'quote':self.data['source_lines']['1249'],'filing':self.data['facts']['selected_filing']['accessionNumber'],'period_end':'2026-09-30'}
  text='In the first quarter of fiscal year 2027, cloud revenue increased 30%.'
  entries=report_numbers(self.compiler().prose(text,[record]));self.assertEqual([e['value'] for e in entries],['2027','30'])
  evidence=SavedEvidence(self.folder)
  self.assertEqual(entries[0]['source']['line'],1245)
  self.assertTrue(all(evidence.code_check(e)[0]=='correct' for e in entries))
  bad=next(e for e in report_numbers(self.compiler().prose(text.replace('2027','2026'),[record])) if e['value']=='30')
  self.assertEqual(evidence.code_check(bad)[0],'wrong')

 def test_explicit_value_date_overrides_current_quarter_highlights_heading(self):
  from period_binding import PeriodResolver
  text=self.text.replace(self.data['source_lines']['1249'],'Cloud revenue was $63.9 billion at September 30, 2025.')
  binding=PeriodResolver({'10-Q':text}).bind('10-Q',1249,'63.9')
  self.assertEqual(binding['period_end'],'2025-09-30')
  self.assertNotEqual(binding['method'],'quarter highlights heading')
 def test_saved_paired_quarter_values_and_units_reject_swapped_years(self):
  evidence=SavedEvidence(self.folder)
  for line,values in [(1567,{'6':('2026-09-30','million shares'),'8':('2025-09-30','million shares'),'2.9':('2026-09-30','USD billion'),'4':('2025-09-30','USD billion')}),(1569,{'7.3':('2026-09-30','USD billion'),'6.8':('2025-09-30','USD billion')})]:
   record={'source_id':f'10-Q:L{line}','kind':'line','document':'10-Q','line':line,'quote':self.data['source_lines'][str(line)],'filing':self.data['facts']['selected_filing']['accessionNumber'],'period_end':'2026-09-30'}
   entries=report_numbers(self.compiler().prose(record['quote'],[record],source_quote=True))
   for value,(end,unit) in values.items():
    e=next(e for e in entries if e['value']==value);self.assertEqual(e['source']['period_end'],end);self.assertEqual(e['source']['unit'],unit);self.assertEqual(evidence.code_check(e)[0],'correct')
    bad=deepcopy(e);bad['source']['period_end']='2025-09-30' if end=='2026-09-30' else '2026-09-30';self.assertEqual(evidence.code_check(bad)[0],'wrong')
    bad=deepcopy(e);bad['source']['unit']='USD millions';self.assertEqual(evidence.code_check(bad)[0],'wrong')
    bad=deepcopy(e);bad['source']['quote']=e['display'];self.assertEqual(evidence.code_check(bad)[0],'unsupported')
 def test_saved_adjacent_quarter_comparison_headings_and_exact_product_name(self):
  evidence=SavedEvidence(self.folder)
  for line,value in [(1339,'19'),(1339,'14.6'),(1438,'901'),(1438,'11')]:
   binding=evidence.periods.bind('10-Q',line,value)
   self.assertEqual(binding['method'],'quarter comparison heading');self.assertEqual(binding['period_end'],'2026-09-30')
   self.assertIn(line-1,binding['evidence'])
  entries=report_numbers('Dynamics 365 revenue was $365 million, up 17% in fiscal 2027.')
  self.assertEqual([e['value'] for e in entries],['365','17','2027'])

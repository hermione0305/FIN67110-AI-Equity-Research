"""Actual saved Q4 table, abbreviated dates and GAAP/adjusted separation; offline."""
import json,tempfile,unittest
from pathlib import Path
from copy import deepcopy
from types import SimpleNamespace
from quarterly_evidence import quarter_records,QUARTER_IDS
from team_runtime import ReportCompiler
from desk_verifier import SavedEvidence,report_numbers,arithmetic
from period_binding import PeriodResolver

class SavedAnnualQuarterTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.data=json.loads((Path(__file__).parent/'test_fixtures/adi_q4_release_saved.json').read_text())
 def parse(self,text=None,matches=None):return quarter_records(text or self.data['release'],matches or self.data['matches'],self.data['accession'])
 def test_kroger_reviewed_quarter_requires_identical_exhibit_and_accession(self):
  folder=Path(__file__).parent/'checkpoint_evidence/checkpoint4/kroger'
  text=(folder/'team/earnings_release_99_1.txt').read_text(encoding='utf-8')
  accession='0001104659-26-134087'
  records=quarter_records(text,{},accession)
  self.assertEqual([records[key]['value'] for key in QUARTER_IDS[:3]],['34874','33859','1.11'])
  self.assertEqual(records[QUARTER_IDS[0]]['period_end'],'2026-11-07')
  self.assertIsNone(quarter_records(text.replace('34,874','34,875'),{},accession)[QUARTER_IDS[0]]['value'])
  self.assertIsNone(quarter_records(text,{},'0001104659-26-134088')[QUARTER_IDS[0]]['value'])
  evidence=SavedEvidence(folder/'team')
  for key in QUARTER_IDS[:3]:
   row=records[key]
   source=dict(row,kind='line')
   self.assertEqual(evidence.check_source(row['value'],source)[0],'correct')
   self.assertEqual(evidence.check_source(row['value'],dict(source,period_end='2026-01-31'))[0],'wrong')
 def test_exact_q4_table_values_units_periods_and_growth(self):
  rows=self.parse();a,b,eps,growth=[rows[k] for k in QUARTER_IDS]
  self.assertEqual([a['value'],b['value'],eps['value']],['4373420','3076117','3.4'])
  self.assertEqual([a['line'],b['line'],eps['line']],[122,122,159])
  self.assertEqual(a['unit'],'USD thousands');self.assertEqual(eps['unit'],'USD/share')
  self.assertEqual(a['period_end'],'2026-10-31');self.assertEqual(b['period_end'],'2025-11-01')
  self.assertEqual(a['duration'],'3 months');self.assertEqual(growth['value'],'42.173396')
  self.assertNotIn(370,[e['line'] for e in eps['period_evidence']])
  self.assertIn(361,[e['line'] for e in eps['period_evidence']])
 def test_month_abbreviation_and_caption_support_do_not_rewrite_quotes(self):
  rows=self.parse();lines=self.data['release'].splitlines()
  for r in rows.values():
   if r['kind']=='quarter_fact':
    self.assertEqual(r['quote'],lines[r['line']-1])
    self.assertTrue(all(e['quote']==lines[e['line']-1] for e in r['period_evidence']))
  self.assertIn('Oct. 31, 2026',rows[QUARTER_IDS[0]]['period_evidence'][-1]['quote'])
 def test_full_year_adjusted_values_and_share_counts_never_replace_gaap_q4(self):
  text=self.data['release'].replace('Adjusted diluted EPS* | $ | 4.06','Adjusted diluted EPS* | $ | 999.99')
  matches=deepcopy(self.data['matches']);matches['diluted_eps'][0]['text']=text.splitlines()[369]
  self.assertEqual(self.parse(text,matches)[QUARTER_IDS[2]]['value'],'3.4')
  text=self.data['release'].replace('Diluted earnings per common share | $ | 3.40','Diluted earnings per common share | $ | 9.99')
  self.assertIsNone(self.parse(text)[QUARTER_IDS[2]]['value'])
  text=self.data['release'].replace('| Three Months Ended | | Twelve Months Ended','| Twelve Months Ended | | Twelve Months Ended')
  self.assertIsNone(self.parse(text)[QUARTER_IDS[0]]['value'])
 def test_quarter_records_pass_code_and_swapped_year_or_annual_duration_fails(self):
  rows=self.parse()
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'earnings_release_99_1.txt').write_text(self.data['release']);(p/'verification_facts.json').write_text(json.dumps({'documents':{'earnings_release_99_1':self.data['accession']}}))
   compiler=ReportCompiler(SimpleNamespace(bundle=SimpleNamespace(sources=rows,required_quarter_metrics=list(QUARTER_IDS),desk=SimpleNamespace(folder=lambda:p))))
   entries=report_numbers('\n'.join(compiler.metric(r) for r in rows.values()));self.assertEqual(len(entries),4)
   evidence=SavedEvidence(p);self.assertTrue(all(evidence.code_check(e)[0]=='correct' for e in entries))
   bad=deepcopy(entries[0]);bad['source']['period_end']='2025-11-01';self.assertEqual(evidence.code_check(bad)[0],'wrong')
   bad=deepcopy(entries[0]);bad['source']['duration']='12 months';self.assertEqual(evidence.code_check(bad)[0],'wrong')
 def test_end_market_column_groups_keep_growth_distinct_from_mix(self):
  resolver=PeriodResolver({'release':self.data['release']})
  for value,end,label in [('2193592','2026-10-31','revenue'),('50','2026-10-31','% of revenue'),('55','2026-10-31','y/y %'),('1418811','2025-11-01','revenue'),('46','2025-11-01','% of revenue')]:
   r=resolver.bind('release',285,value);self.assertEqual(r['period_end'],end);self.assertEqual(r['column_label'],label)
  resolver=PeriodResolver({'release':self.data['release'].replace('| Revenue | | % of revenue* | | Y/Y % | | Revenue | | % of revenue*','| Unclear | Unclear')})
  self.assertEqual(resolver.bind('release',285,'55')['status'],'unresolved')
 def test_n00064_is_exact_saved_input_arithmetic_not_the_model_proposal(self):
  r=self.data['N00064'];value,display=arithmetic(r['expression'],r['inputs'],r['decimal_places'])
  self.assertEqual(value,'0.240866');self.assertEqual(display,r['display']);self.assertNotEqual(value,'0.240846')
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'facts.json').write_text(json.dumps(self.data['facts']));self.assertEqual(SavedEvidence(p).code_check(r)[0],'correct')
 def test_exact_version_identifier_does_not_hide_financial_decimals(self):
  entries=report_numbers('CodeFusion Studio 2.0 had revenue of $2.0 million, up 2.0% in fiscal 2026.')
  self.assertEqual([e['value'] for e in entries],['2','2','2026'])
 def test_calendar_comes_from_original_explicit_fiscal_definition(self):
  r=PeriodResolver({'annual':self.data['calendar_line']})
  self.assertEqual(r.calendars['annual']['2025']['period_end'],'2025-11-01')
  self.assertEqual(r.calendars['annual']['2024']['duration'],'53 weeks')
  r=PeriodResolver({'release':self.data['release']})
  self.assertEqual(r.calendars['release']['2026']['period_end'],'2026-10-31')
  self.assertNotIn('2027',r.calendars['release'])

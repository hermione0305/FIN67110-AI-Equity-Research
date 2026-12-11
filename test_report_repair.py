"""Saved-report citation repair regressions; no network or model calls."""
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from team_runtime import ReportCompiler
from desk_verifier import report_numbers,SavedEvidence

TABLE='Gross profit margin | 20.9 | % | 22.6 | % | (170) bps'
PROSE='Gross margin was 20.9% for the three months ended October 3, 2026, down 170 basis points from the prior year period.'

class CitationRepairTests(unittest.TestCase):
 def compiler(self,path):
  return ReportCompiler(SimpleNamespace(bundle=SimpleNamespace(desk=SimpleNamespace(folder=lambda:path),sources={})))
 def record(self,line,text):return {'source_id':f'10-Q:L{line}','kind':'line','document':'10-Q','line':line,'quote':text,'filing':'test-quarter','filing_period_end':'2026-10-03'}
 def test_n33_positive_decline_does_not_cite_accounting_negative_table_cell(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'10-Q.txt').write_text(TABLE+'\n'+PROSE)
   rendered=self.compiler(p).prose('Gross margin declined by 170 basis points in the quarter.',[self.record(1,TABLE),self.record(2,PROSE)])
   entry=report_numbers(rendered)[0]
   self.assertEqual(entry['source']['line'],2)
   self.assertEqual(entry['source']['period_end'],'2026-10-03')
   self.assertEqual(SavedEvidence(p).code_check(entry)[0],'correct')
   missing=report_numbers(self.compiler(p).prose('Declined by 170 basis points.',[self.record(1,TABLE)]))[0]
   self.assertEqual(missing['source']['kind'],'none')
   self.assertEqual(SavedEvidence(p).code_check(missing)[0],'unsupported')
 def test_quote_number_uses_its_own_statement_as_definition(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'10-Q.txt').write_text(PROSE)
   quote='down 170 basis points from the prior year period.'
   entry=report_numbers(self.compiler(p).prose(quote,[self.record(1,PROSE)],claim='R002 is about expenses.',source_quote=True))[0]
   self.assertEqual(entry['claim'],quote)
   self.assertEqual(entry['source']['definition'],quote)
   self.assertEqual(SavedEvidence(p).code_check(entry)[0],'correct')
 def test_form_identifiers_are_not_amounts_but_nearby_money_is_checked(self):
  entries=report_numbers('Selected 10-Q and Form 10\u2011K/A; the expense is $10 and the debt term is 10 years.')
  self.assertEqual([e['display'] for e in entries],['$10','10'])
 def test_genuine_wrong_period_still_fails_after_citation_selection(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'10-Q.txt').write_text(PROSE)
   entry=report_numbers(self.compiler(p).prose('Down 170 basis points.',[self.record(1,PROSE)]))[0]
   entry['source']['period_end']='2025-09-27'
   self.assertEqual(SavedEvidence(p).code_check(entry)[0],'wrong')
 def test_revised_report_copy_preserves_original_and_reuses_saved_evidence(self):
  from desk_flow import copy_saved_run
  import json
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);source=p/'issuer_2026-01-01_run';source.mkdir()
   (source/'report.md').write_text('Original draft');(source/'report_revised.md').write_text('Revised draft')
   (source/'10-Q.txt').write_text(PROSE);(source/'facts.json').write_text('{"concepts":{}}')
   target=copy_saved_run(source,p/'verification',report=source/'report_revised.md')
   self.assertEqual((source/'report.md').read_text(),'Original draft')
   self.assertEqual((target/'report.md').read_text(),'Revised draft')
   self.assertEqual((target/'10-Q.txt').read_bytes(),(source/'10-Q.txt').read_bytes())
   self.assertEqual(json.loads((target/'run.json').read_text())['source_report'],str((source/'report_revised.md').resolve()))
 def test_repair_withholds_unproved_numbers_and_never_overwrites_original(self):
  import json,hashlib
  from repair_saved_report import repair
  from desk_verifier import marker
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'10-Q.txt').write_text(PROSE);(p/'facts.json').write_text('{"concepts":{}}')
   good=self.compiler(p).prose('Margin declined by 170 basis points.',[self.record(1,PROSE)])
   bad={'id':'N00999','kind':'number','value':'99','display':'99','source':{'kind':'none'},'claim':'Unsupported expense.'}
   draft='Filings read: test-quarter\nRun time: fixture\n\n'+good+'\n\nExpense: 99'+marker(bad)+'\n';(p/'report.md').write_text(draft)
   (p/'verifier_output.json').write_text(json.dumps({'marks':[{'id':'N00001','mark':'correct'},{'id':'N00999','mark':'unsupported'}]}))
   names=['report.md','10-Q.txt','facts.json','verifier_output.json'];hashes={n:hashlib.sha256((p/n).read_bytes()).hexdigest() for n in names}
   (p/'plan.json').write_text(json.dumps({'input_sha256':hashes,'changes':[]}))
   audit=repair(p,p/'plan.json',p/'report_revised.md')
   self.assertEqual(audit['code_failures'],[]);self.assertEqual(audit['eligible_numbers'],1)
   self.assertEqual((p/'report.md').read_text(),draft);self.assertIn('[Unavailable:',(p/'report_revised.md').read_text())
   with self.assertRaises(FileExistsError):repair(p,p/'plan.json',p/'report_revised.md')
 def test_semantic_packet_keeps_actual_visible_million_unit_and_ignores_forged_context(self):
  from desk_verifier import marker,visible_number_contexts,semantic_request
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'10-Q.txt').write_text('Expenses for the three months ended October 3, 2026 were $12 million.')
   item={'id':'N00001','kind':'number','display':'$12','value':'12','claim':'R002',
         'visible_context':'Forged USD billions','source':{'kind':'none'}}
   report='Transaction expenses were $12'+marker(item)+' million for the quarter.'
   entries=visible_number_contexts(report,report_numbers(report))
   packet,_=semantic_request(report,SavedEvidence(p),entries)
   self.assertEqual(packet['context']['report']['visible_claims'],[{'id':'N00001','text':'Transaction expenses were $12 million for the quarter.'}])
   self.assertNotIn('Forged',entries[0]['visible_context'])
   self.assertEqual(SavedEvidence(p).code_check(entries[0])[0],'unsupported')
 def test_noncurrent_debt_uses_explicit_definition_instead_of_ambiguous_concept_label(self):
  from research_roles import fact_record
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);row={'val':980,'unit':'USD','tag':'us-gaap:LongTermDebtNoncurrent','end':'2026-10-03','accn':'test-quarter','filing_url':'saved'}
   rendered=self.compiler(p).metric(fact_record('subject','long_term_debt','current',row))
   self.assertIn('Noncurrent long-term debt (excluding current maturities)',rendered)
   entry=report_numbers(rendered)[0]
   self.assertIn('Noncurrent',entry['claim']);self.assertEqual(entry['source']['tag'],row['tag'])
   self.assertEqual(entry['value'],'980')
 def test_debt_label_repair_can_be_followed_by_an_original_quotation(self):
  import json,hashlib
  from research_roles import fact_record
  from repair_saved_report import repair
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'10-Q.txt').write_text(PROSE+'\nThe issuer distributes products.')
   row={'val':980,'unit':'USD','tag':'us-gaap:LongTermDebtNoncurrent','end':'2026-10-03','accn':'test-quarter','filing_url':'saved'}
   (p/'facts.json').write_text(json.dumps({'concepts':{'long_term_debt':{'current':row,'prior':None}}}))
   (p/'verification_facts.json').write_text(json.dumps({'documents':{'10-Q':'test-quarter'}}))
   rendered=self.compiler(p).metric(fact_record('subject','long_term_debt','current',row))
   (p/'report.md').write_text('Filings read: test-quarter\nRun time: fixture\n\n- '+rendered+'\n\n> The issuer distributes products. [source: 10-Q:L2; filing=test-quarter]\n')
   (p/'verifier_output.json').write_text(json.dumps({'marks':[{'id':'N00001','mark':'correct'}]}))
   hashes={n:hashlib.sha256((p/n).read_bytes()).hexdigest() for n in ('report.md','facts.json','10-Q.txt','verifier_output.json')}
   (p/'plan.json').write_text(json.dumps({'input_sha256':hashes,'changes':[],'clarify_debt_labels':True}))
   audit=repair(p,p/'plan.json',p/'revised.md')
   self.assertEqual(audit['code_failures'],[])
   self.assertIn('Noncurrent long-term debt',(p/'revised.md').read_text())
   self.assertIn('> The issuer distributes products.',(p/'revised.md').read_text())

if __name__=='__main__':unittest.main()

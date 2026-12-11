import json,tempfile,unittest
from pathlib import Path
from spinoff_seeker import resume


def row(cik='1'):
 return {'cik':cik,'name':'Fixture','facts':{},'inspection_complete':True}
def registrations(cik='1'):
 return [{'cik':cik,'date':'2010-01-01','form':'10-12B','accession':'0000000001-10-000001'}]

class ResumeTests(unittest.TestCase):
 def source(self,path):
  path.mkdir();(path/'run_input.json').write_text(json.dumps({'start_date':'2025-11-10','asof':'2026-11-12','discovery_start':'1994-01-01'}))
  (path/'factors.json').write_text('{}');(path/'candidates.json').write_text(json.dumps({'registrations':{'1':registrations()}}))
 def test_only_durable_valid_complete_results_are_skipped(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp);self.source(p/'source')
   state=resume.RunState(p/'source',{'1':registrations()},'2026-11-12')
   self.assertFalse(state.complete('1'))
   state.commit(row(),[],retryable=True);self.assertFalse(state.complete('1'))
   state.commit(row(),[],retryable=False);self.assertTrue(state.complete('1'))
   reopened=resume.RunState(p/'source',{'1':registrations()},'2026-11-12');self.assertTrue(reopened.complete('1'))
   f=p/'source/results/1.json';x=json.loads(f.read_text());x['row']['name']='altered';f.write_text(json.dumps(x))
   self.assertFalse(resume.RunState(p/'source',{'1':registrations()},'2026-11-12').complete('1'))
 def test_interruption_before_commit_is_retried_and_completed_not_repeated(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp);self.source(p/'source');groups={'1':registrations(),'2':registrations('2')}
   state=resume.RunState(p/'source',groups,'2026-11-12');calls=[]
   def process(cik):
    calls.append(cik)
    if cik=='2':raise KeyboardInterrupt()
    state.commit(row(cik),[])
   with self.assertRaises(KeyboardInterrupt):
    for cik in groups:process(cik)
   nextstate=resume.RunState(p/'next',groups,'2026-11-12',sources=[p/'source'])
   for cik in groups:
    if not nextstate.complete(cik):calls.append(cik);nextstate.commit(row(cik),[])
   self.assertEqual(calls,['1','2','2']);self.assertEqual(len(nextstate.rows),2)
 def test_legacy_partial_tail_and_error_row_are_not_treated_as_success(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp);self.source(p/'source')
   rows=[row('1'),dict(row('2'),inspection_error='HTTP 503')]
   (p/'source/registry.partial.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows)+'{"cik":')
   events=[{'event':'candidates_started','cik':'1'},{'event':'filings_started','cik':'1','accession':'a'},{'event':'filings_completed','cik':'1','accession':'a'},{'event':'candidates_completed','cik':'1'}]
   (p/'source/progress.jsonl').write_text(''.join(json.dumps(e)+'\n' for e in events))
   s=resume.RunState(p/'next',{'1':registrations(),'2':registrations('2')},'2026-11-12',sources=[p/'source'])
   self.assertTrue(s.complete('1'));self.assertFalse(s.complete('2'))
 def test_frozen_asof_and_registration_signature_must_match(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp);self.source(p/'source');s=resume.RunState(p/'source',{'1':registrations()},'2026-11-12');s.commit(row(),[])
   self.assertFalse(resume.RunState(p/'next',{'1':registrations()},'2026-11-13',sources=[p/'source']).complete('1'))
   changed=registrations();changed[0]['date']='2020-01-01'
   self.assertFalse(resume.RunState(p/'other',{'1':changed},'2026-11-12',sources=[p/'source']).complete('1'))

class AttachmentPolicyTests(unittest.TestCase):
 def test_registration_does_not_expand_to_every_contract(self):
  from spinoff_seeker.seeker import attachment_relevant
  docs=[{'text':'INFORMATION STATEMENT\nThe spin-off will occur. The equity awards are described in Exhibit 10.3.'}]
  self.assertTrue(attachment_relevant('10-12B','EX-99.1','Information Statement',docs))
  self.assertTrue(attachment_relevant('10-12B','EX-2.1','Distribution Agreement',docs))
  self.assertTrue(attachment_relevant('10-12B','EX-10.3','Agreement',docs))
  self.assertFalse(attachment_relevant('10-12B','EX-10.9','Timberland lease',docs))
  self.assertFalse(attachment_relevant('10-12B','EX-4.8','Indenture',docs))
 def test_legacy_complete_submission_selects_primary_and_information_statement(self):
  from spinoff_seeker.seeker import split_submission
  raw=b'<DOCUMENT>\n<TYPE>10-12B\n<SEQUENCE>1\n<TEXT>\n<p>Registration.</p>\n</TEXT>\n</DOCUMENT>\n<DOCUMENT>\n<TYPE>EX-99.1\n<SEQUENCE>2\n<TEXT>INFORMATION STATEMENT\n</TEXT>\n</DOCUMENT>'
  docs=split_submission(raw)
  self.assertEqual([r['kind'] for r in docs],['10-12B','EX-99.1']);self.assertIn(b'INFORMATION STATEMENT',docs[1]['raw'])

class InterruptedIntegration(unittest.TestCase):
 def test_actual_cli_interrupt_resume_and_transient_retry(self):
  import contextlib,io
  from unittest.mock import patch
  from datetime import date
  from collections import Counter
  from spinoff_seeker import seeker as s
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);seed=root/'seed';seed.mkdir();out=root/'runs'
   asof=date.today().isoformat();start=(date.today()-s.timedelta(days=15)).isoformat();day=(date.today()-s.timedelta(days=5))
   groups={str(i):[{'cik':str(i),'name':'Fixture '+str(i),'date':'2010-01-01','form':'10-12B','accession':f'000000000{i}-10-000001'}] for i in (1,2,3)}
   (seed/'run_input.json').write_text(json.dumps({'start_date':start,'asof':asof,'discovery_start':'1994-01-01'}));(seed/'factors.json').write_text(json.dumps(s.default_factors()));(seed/'candidates.json').write_text(json.dumps({'registrations':groups}));(seed/'checkpoint.json').write_text(json.dumps({'edgar_index_date':asof}))
   original={p.name:p.read_bytes() for p in seed.iterdir()};calls=Counter();interrupted=[False];failed=[False];corpus={}
   identity='https://www.sec.gov/files/company_tickers_exchange.json';corpus[identity]=json.dumps({'fields':['cik','name','ticker','exchange'],'data':[]}).encode()
   for cik,rows in groups.items():
    r=rows[0];acc,folder,index=s.filing_url(r)
    corpus[index]=b'<table class="tableFile"><tr><td>1</td><td>Registration</td><td><a href="main.htm">main.htm</a></td><td>10-12B</td></tr><tr><td>2</td><td>Information Statement</td><td><a href="info.htm">info.htm</a></td><td>EX-99.1</td></tr></table>'
    corpus[folder+'index.json']=json.dumps({'directory':{'item':[{'name':'main.htm'},{'name':'info.htm'}]}}).encode()
    corpus[folder+'main.htm']=b'<p>Registration; information statement is attached.</p>'
    text='INFORMATION STATEMENT\nThe distribution occurred on '+day.strftime('%B %d, %Y')+'.\nThe record date is '+(day-s.timedelta(days=2)).strftime('%B %d, %Y')+'.'
    corpus[folder+'info.htm']=('<h1>INFORMATION STATEMENT</h1><p>'+text.replace('\n','</p><p>')+'</p>').encode()
   def get(url,**kwargs):
    calls[url]+=1
    if '/2/' in url and url.endswith('info.htm') and not interrupted[0]:interrupted[0]=True;raise KeyboardInterrupt()
    if '/3/' in url and url.endswith('info.htm') and not failed[0]:failed[0]=True;return type('R',(),{'status_code':503,'headers':{},'content':b'busy'})()
    return type('R',(),{'status_code':200,'headers':{},'content':corpus[url]})()
   original_client=s.SecClient
   def client(*a,**kw):return original_client(*a,get=get,sleep=lambda _:None,**kw)
   def own(client,cik):return [dict(groups[cik][0],index_source='fixture'),{'cik':cik,'name':'Fixture '+cik,'form':'10-Q','date':asof,'accession':'post-'+cik,'index_source':'fixture'}]
   with patch.object(s,'SecClient',side_effect=client),patch.object(s,'own_filings',side_effect=own),patch('dotenv.dotenv_values',return_value={'SEC_USER_AGENT':'Fixture contact@example.invalid'}),contextlib.redirect_stdout(io.StringIO()):
    with self.assertRaises(KeyboardInterrupt):s.main(['--resume-from',str(seed),'--output',str(out)])
    first=sorted(out.iterdir())[-1];self.assertTrue((first/'results/1.json').exists());self.assertFalse((first/'results/2.json').exists())
    s.main(['--resume-from',str(first),'--output',str(out)])
    second=sorted(out.iterdir())[-1];r=json.loads((second/'results/3.json').read_text());self.assertEqual(r['status'],'retryable_failed')
    s.main(['--resume-from',str(second),'--output',str(out)])
   third=sorted(out.iterdir())[-1];status=json.loads((third/'run_status.json').read_text());self.assertEqual(status['candidates_completed'],3);self.assertEqual(status['candidates_remaining'],0)
   for cik in groups:
    url=s.filing_url(groups[cik][0])[1]+'main.htm';self.assertEqual(calls[url],1)
   self.assertGreater(json.loads((third/'progress.json').read_text())['documents_reused'],0)
   self.assertEqual(original,{p.name:p.read_bytes() for p in seed.iterdir()})
   final=json.loads((third/'registry.json').read_text());self.assertEqual(len(final['names']),3)
   self.assertTrue(all(r['facts']['distribution_date']['value']==day.isoformat() for r in final['names']))
   self.assertTrue((third/'report.md').read_text().endswith('screens, not recommendations\n'))

class CacheIntegrity(unittest.TestCase):
 def test_corrupt_download_is_not_reused(self):
  import hashlib
  from unittest.mock import Mock
  from spinoff_seeker.seeker import SecClient
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);old=root/'old/edgar_cache';old.mkdir(parents=True);url='https://www.sec.gov/fixture';key=hashlib.sha256(url.encode()).hexdigest()
   (old/key).write_bytes(b'partial');(old/'manifest.json').write_text(json.dumps([{'url':url,'cache_key':key,'sha256':hashlib.sha256(b'complete').hexdigest()}]))
   get=Mock(return_value=type('R',(),{'status_code':200,'headers':{},'content':b'complete'})())
   c=SecClient('Fixture contact@example.invalid',root/'new/edgar_cache',get=get,cache_from=old.parent)
   self.assertEqual(c.get(url),b'complete');self.assertEqual(get.call_count,1)
 def test_metadata_warnings_survive_another_continuation(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);source=root/'source';source.mkdir();(source/'resume_metadata.json').write_text(json.dumps({'warnings':['Earlier warning text was unavailable.']}))
   s=resume.RunState(root/'next',{'1':registrations()},'2026-11-12',sources=[source]);s.persist_imports()
   again=resume.RunState(root/'last',{'1':registrations()},'2026-11-12',sources=[root/'next'])
   self.assertIn('Earlier warning text was unavailable.',again.warnings)

class ReferencePolicy(unittest.TestCase):
 def test_unrelated_lease_reference_does_not_expand_old_history(self):
  from spinoff_seeker.seeker import filing_references
  raw=b'<table><tr><td>Timberland Lease</td><td><a href="/Archives/edgar/data/2/000000000224000003/report.htm">lease</a></td></tr><tr><td>Equity incentive plan</td><td><a href="/Archives/edgar/data/2/000000000224000004/report.htm">plan</a></td></tr></table>'
  refs=filing_references(raw);self.assertNotIn('0000000002-24-000003',refs);self.assertIn('0000000002-24-000004',refs)
 def test_information_statement_description_independent_of_exhibit_type(self):
  from spinoff_seeker.seeker import attachment_relevant
  self.assertTrue(attachment_relevant('10-12B','EX-2.1','Information Statement',[]))

class CompleteTextTests(unittest.TestCase):
 def test_orphan_div_text_and_table_values_both_survive(self):
  from spinoff_seeker.seeker import html_text,information_statement
  raw=b'<div>INFORMATION STATEMENT</div><div>The distribution occurred on November 1, 2026.</div><table><tr><td>Directors as a group</td><td>12.5%</td></tr></table><p>Final disclosure.</p>'
  text=html_text(raw);self.assertIn('The distribution occurred on November 1, 2026.',text);self.assertIn('Directors as a group 12.5%',text)
  self.assertTrue(information_statement([{'text':text}]))
 def test_qualified_heading_counts_but_a_reference_alone_does_not(self):
  from spinoff_seeker.seeker import information_statement
  self.assertTrue(information_statement([{'text':'PRELIMINARY INFORMATION STATEMENT — Subject to Completion'}]))
  self.assertFalse(information_statement([{'text':'We refer to the information statement filed earlier.'}]))
 def test_inline_viewer_document_link_is_unwrapped_without_sgml_fallback(self):
  from spinoff_seeker import seeker as s
  class C:
   def text(self,url):return '<table class="tableFile"><tr><td>1</td><td>Report</td><td><a href="/ix?doc=/Archives/edgar/data/1/a/main.htm">main.htm</a></td><td>8-K</td></tr></table>'
   def json(self,url):return {'directory':{'item':[{'name':'main.htm'}]}}
   def get(self,url):
    self.url=url;return b'<div>Material event.</div>'
  with tempfile.TemporaryDirectory() as tmp:
   c=C();r=s.read_filing(c,{'cik':'1','form':'8-K','date':'2026-01-01','accession':'0000000001-26-000001'},Path(tmp))
   self.assertEqual(len(r),1);self.assertTrue(c.url.endswith('/main.htm'));self.assertIn('Material event.',r[0]['text'])

class ExplicitSeparationFacts(unittest.TestCase):
 def test_parent_alias_dates_and_ratio_are_sourced_not_guessed(self):
  from spinoff_seeker import seeker as s
  companies={'90':{'name':'PARENT FIXTURE, INC.','source':{'document':'identity','quote':'CIK 90 PARENT FIXTURE, INC.'}}}
  text=('INFORMATION STATEMENT\nParent Fixture, Inc. (“Parent”) will distribute our common stock.\n'
        'We are a wholly owned subsidiary of Parent.\nThe record date for the distribution is the close of business on November 1, 2026.\n'
        'The distribution date is expected to be on November 5, 2026, subject to conditions.\n'
        'Holders will receive one share of our common stock for every one share of Parent common stock held.\n')
  f=s.extract([s.document('10-12B','1','2026-10-01','a','fixture',text)],companies)
  self.assertEqual(f['parent_cik']['value'],'90');self.assertEqual(f['record_date']['value'],'2026-11-01');self.assertEqual(f['distribution_date']['value'],'2026-11-05')
  self.assertIn('one share',f['distribution_ratio']['value'])
  placeholders=s.document('10-12B','1','2026-10-02','b','fixture','INFORMATION STATEMENT\nThe distribution date is expected to be on [•], 2027.\nAssuming a distribution ratio of one share for every two shares, for pro forma illustration only.')
  missing=s.extract([placeholders],companies);self.assertIsNone(missing['distribution_date']);self.assertIsNone(missing['distribution_ratio'])

class DistributionConfirmation(unittest.TestCase):
 def test_company_period_and_previously_announced_completion(self):
  from spinoff_seeker import seeker as s
  d=s.document('8-K','90','2026-11-06','a','fixture','On November 5, 2026, Parent Fixture, Inc. (“Parent”) completed its previously announced separation into a new company, Child Fixture Inc.')
  self.assertEqual(s.completed_distribution(d,'Child Fixture Inc.')['value'],'2026-11-05')
 def test_html_comments_are_not_filing_facts(self):
  from spinoff_seeker.seeker import html_text,information_statement
  text=html_text(b'<!-- INFORMATION STATEMENT --><div>Registration only.</div><!-- The distribution occurred on November 1, 2026. -->')
  self.assertFalse(information_statement([{'text':text}]))
  self.assertNotIn('distribution occurred',text)

class PlaceholderFacts(unittest.TestCase):
 def test_unset_ratio_is_missing_not_a_fact(self):
  from spinoff_seeker import seeker as s
  d=s.document('10-12B','1','2026-01-01','a','fixture','INFORMATION STATEMENT\nThe distribution ratio is [•] shares for every [•] shares of Parent common stock.')
  self.assertIsNone(s.extract([d],{})['distribution_ratio'])

class AuditComparison(unittest.TestCase):
 def test_nonzero_weights_unchanged_and_tampering_detected(self):
  from spinoff_seeker.audit import compare_scores
  from copy import deepcopy
  original={'ranked':[{'cik':'1','scores':{'market_cap':{'points':50},'insider_ownership':{'points':30},'equity_incentives':{'points':20}}}],'unranked':[]}
  changed=deepcopy(original);changed['ranked'][0]['scores']['market_cap']['points']=0
  self.assertTrue(compare_scores(original,changed,'market_cap')['passed'])
  changed['ranked'][0]['scores']['insider_ownership']['points']=42
  self.assertFalse(compare_scores(original,changed,'market_cap')['passed'])

class LegacyTextPerformance(unittest.TestCase):
 def test_uppercase_legacy_paragraph_does_not_backtrack(self):
  import subprocess,sys
  code="from spinoff_seeker.seeker import extract,document; extract([document('10-12B','1','1996-01-01','a','fixture','INFORMATION STATEMENT\\n'+'UPPERCASE WORDS '*3000)],{'2':{'name':'Fixture Parent Inc.','source':{}}})"
  subprocess.run([sys.executable,'-B','-c',code],check=True,timeout=3,capture_output=True)
 def test_plaintext_blank_paragraphs_remain_source_boundaries(self):
  from spinoff_seeker.seeker import html_text,information_statement
  text=html_text(b'FORM 10\n\nINFORMATION STATEMENT\n\nThe distribution occurred on November 1, 2026.\n')
  self.assertTrue(information_statement([{'text':text}]))
  self.assertIn('\nThe distribution occurred',text)

class WatchQualification(unittest.TestCase):
 def test_uninspected_registration_is_not_a_qualifying_watch_name(self):
  from spinoff_seeker import seeker as s
  from datetime import date
  r={'cik':'1','name':'Fixture','registration_date':'2010-01-01','facts':{k:None for k in s.FIELDS},'information_statement':None,'inspection_complete':False,'drop_evidence':[],'parent_distribution':None,'trading_evidence':None,'listing_evidence':None}
  out=s.screen([r],date(2025,1,1),date(2026,1,1),s.default_factors());self.assertEqual(len(out['unranked']),1);self.assertEqual(len(out['watch']),0)

"""Invented entities, filings and prices only; sockets are blocked by test runner."""
import unittest
from pathlib import Path
from datetime import date,datetime
from decimal import Decimal
from spinoff_seeker import seeker as s
from closing_price import first_close_after,Session,PriceDataError

def fact(value):
 return {'value':value,'sources':[{'filing':'test-accession','form':'10-12B','document':'fixture','section':'Information Statement','quote':'fixture evidence','line':1}]}
def row(cik='1',cap='100',insider='10',awards=True,day='2026-01-01'):
 return {'cik':cik,'name':'Fixture '+cik,'registration_date':'2025-12-01','information_statement':True,'drop_evidence':[],
 'facts':{k:fact(v) for k,v in {'distribution_date':day,'record_date':'2025-12-20','parent_name':'Parent fixture','parent_cik':'2','distribution_ratio':'1 for 5','shares_at_separation':'10','insider_percent':insider,'equity_awards':awards,'ticker':'FIX','calendar':'NYSE','us_listing':True}.items()},
 'parent_distribution':{**fact(day),'filing_date':'2026-01-02'},'trading_evidence':fact('2026-01-03'),'listing_evidence':None,
 'first_price':{'close':str(Decimal(cap)/10),'trading_date':'2026-01-02','source_url':'fixture'}}

class Rules(unittest.TestCase):
 def test_missing_never_zero(self):
  f=s.extract([s.document('10-12B','1','2025-12-01','a','fixture','INFORMATION STATEMENT\nProposed separation remains subject to conditions.')],{})
  self.assertIsNone(f['distribution_date']);self.assertIsNone(f['insider_percent'])
 def test_drop_reasons_and_later_rescue(self):
  r=row();r['parent_distribution']=None;r['information_statement']=False
  self.assertIn('information statement',s.drop_reason(r)[0])
  for reason in ['fund','registers existing shares without distribution']:
   r['information_statement']=True;r['drop_evidence']=[{'reason':reason,'source':fact(1)['sources'][0],'date':'2025-12-01'}]
   self.assertEqual(s.drop_reason(r)[0],reason)
   r['parent_distribution']={**fact('2026-01-01'),'filing_date':'2026-01-02'};self.assertIsNone(s.drop_reason(r));r['parent_distribution']=None
 def test_parent_cik_and_own_form(self):
  r=row();r['parent_distribution']=None;r['trading_evidence']=None
  p=s.document('8-K','2','2026-01-02','p','fixture','Distribution\nOn January 1, 2026, Parent fixture completed the distribution of Fixture 1 shares.')
  q=s.document('10-Q','1','2026-02-01','q','fixture','Quarterly report')
  s.establish_events(r,[p],[q]);self.assertEqual(r['parent_distribution']['value'],'2026-01-01');self.assertEqual(r['trading_evidence']['value'],'2026-02-01')
  r['trading_evidence']=None;s.establish_events(r,[p],[dict(q,cik='2')]);self.assertIsNone(r['trading_evidence'])
 def test_window_watch_and_listing(self):
  r=row()
  for d,expected in [('2026-01-01','trading'),('2026-01-02','in its window'),('2026-04-01','in its window'),('2026-04-02','past its window')]:self.assertEqual(s.stage(r,date.fromisoformat(d),90),expected)
  r['trading_evidence']=None;self.assertEqual(s.stage(r,date(2026,2,1),90),'registered')
  r['listing_evidence']=fact(True);self.assertEqual(s.stage(r,date(2026,2,1),90),'listing approved')
 def test_unranked_missing_date_and_unknown_awards(self):
  r=row();r['facts']['distribution_date']=None
  out=s.screen([r],date(2026,1,1),date(2026,2,1),s.default_factors());self.assertIn('distribution_date',out['unranked'][0]['reasons'][0])
  a=row(awards=False);b=row('2',awards=None);out=s.screen([a,b],date(2026,1,1),date(2026,2,1),s.default_factors())
  self.assertEqual(out['ranked'][0]['scores']['equity_incentives']['points'],0);self.assertTrue(out['unranked'])
 def test_zero_weight_no_rescale(self):
  rows=[row('1','100','20'),row('2','200','10',False)];f=s.default_factors()
  a=s.screen(rows,date(2026,1,1),date(2026,2,1),f);f['factors']['market_cap']['weight']=0;b=s.screen(rows,date(2026,1,1),date(2026,2,1),f)
  for old in a['ranked']:
   new=next(r for r in b['ranked'] if r['cik']==old['cik'])
   for k in ['insider_ownership','equity_incentives']:self.assertEqual(old['scores'][k]['points'],new['scores'][k]['points'])
   self.assertEqual(new['scores']['market_cap']['points'],0)
  self.assertGreater(a['ranked'][0]['scores']['market_cap']['points'],a['ranked'][1]['scores']['market_cap']['points'])
 def test_start_and_report(self):
  out=s.screen([row(day='2025-12-31'),row('2')],date(2026,1,1),date(2026,2,1),s.default_factors());self.assertEqual(len(out['ranked']),1)
  t=s.render(out,'2026-02-01','2026-01-02','2026-01-31',[])
  self.assertTrue(t.startswith('Run date: 2026-02-01 | Price data date: 2026-01-02 | EDGAR index date: 2026-01-31'));self.assertTrue(t.endswith('screens, not recommendations\n'));self.assertIn('2026-01-02',t)
 def test_explicit_extraction_and_conflicts(self):
  t=('INFORMATION STATEMENT\nThe distribution occurred on January 1, 2026.\nThe record date is December 20, 2025.\n'
  '10,000 shares of common stock will be outstanding immediately after the distribution.\nAll directors and executive officers as a group beneficially own 12.5%.\n'
  'No equity awards tied to our common stock will be granted in connection with the separation.')
  d=s.document('10-12B','1','2025-12-01','a','fixture',t);f=s.extract([d],{})
  self.assertEqual(f['distribution_date']['value'],'2026-01-01');self.assertEqual(f['shares_at_separation']['value'],'10000');self.assertEqual(f['insider_percent']['value'],'12.5');self.assertIs(f['equity_awards']['value'],False)
  c=s.document('10-12B/A','1','2025-12-02','b','fixture','The distribution occurred on January 2, 2026.\nThe distribution occurred on January 3, 2026.')
  self.assertIsNone(s.extract([d,c],{})['distribution_date'])
 def test_awards_need_own_shares(self):
  for text,expected in [('Equity awards tied to our common stock will be granted in connection with the separation.',True),('Awards tied to parent shares may be granted.',None)]:
   f=s.extract([s.document('10-12B','1','2025-01-01','x','fixture',text)],{})['equity_awards'];self.assertEqual(f['value'] if f else None,expected)
 def test_first_regular_close_strict_date_missing_and_no_when_issued(self):
  sessions=[Session(date(2026,1,2),datetime.fromisoformat('2026-01-02T16:00:00-05:00')),Session(date(2026,1,5),datetime.fromisoformat('2026-01-05T16:00:00-05:00'))]
  kw={'session_reader':lambda c,n:(sessions,c),'now':datetime.fromisoformat('2026-01-06T12:00:00-05:00')}
  r=first_close_after('FIX','2026-01-02',price_reader=lambda *a:({date(2026,1,2):'77',date(2026,1,5):'100'},'fixture'),**kw)
  self.assertEqual(r['trading_date'],'2026-01-05');self.assertEqual(r['close'],'100')
  with self.assertRaises(PriceDataError):first_close_after('FIX','2026-01-02',price_reader=lambda *a:({},'fixture'),**kw)
 def test_index_redirect_useragent_and_rate(self):
  self.assertEqual(s.parse_index('1|Fixture|10-12B/A|2026-01-01|edgar/data/1/a.txt')[0]['form'],'10-12B/A')
  import tempfile
  with tempfile.TemporaryDirectory() as d:
   now=[0.0];seen=[]
   def sleep(n):now[0]+=n
   responses=[type('R',(),{'status_code':302,'headers':{'Location':'https://data.sec.gov/next'},'content':b''})(),type('R',(),{'status_code':200,'headers':{},'content':b'ok'})()]
   def get(url,**kw):seen.append((now[0],kw));return responses.pop(0)
   c=s.SecClient('Fixture contact@example.invalid',Path(d),get=get,clock=lambda:now[0],sleep=sleep)
   self.assertEqual(c.get('https://www.sec.gov/test'),b'ok');self.assertGreaterEqual(seen[1][0]-seen[0][0],0.6)
   self.assertTrue(all(r[1]['headers']['User-Agent']=='Fixture contact@example.invalid' for r in seen))
   with self.assertRaises(ValueError):c.get('https://example.invalid/test')
if __name__=='__main__':unittest.main()

class MoreRules(unittest.TestCase):
 def test_incomplete_document_inspection_cannot_rank(self):
  r=row();r['inspection_error']='A registration document could not be inspected.'
  o=s.screen([r],date(2026,1,1),date(2026,2,1),s.default_factors())
  self.assertFalse(o['ranked']);self.assertTrue(o['unranked'])
 def test_date_and_price_marketcap_provenance(self):
  r=row(cap='250');r['facts']['insider_percent']=None
  o=s.screen([r],date(2026,1,1),date(2026,2,1),s.default_factors());self.assertEqual(o['unranked'][0]['inputs']['market_cap'],'250')
  r['facts']['shares_at_separation']=None;o=s.screen([r],date(2026,1,1),date(2026,2,1),s.default_factors());self.assertIsNone(o['unranked'][0]['inputs']['market_cap'])
 def test_parent_name_identity_and_ratio_sources(self):
  companies={'2':{'name':'Parent fixture','source':{'document':'SEC identity fixture'}}}
  d=s.document('10-12B','1','2025-01-01','x','fixture','INFORMATION STATEMENT\nParent fixture will distribute our shares at a ratio of one share for every five shares.\nOur common stock will be listed on NASDAQ under the trading symbol FIX.')
  f=s.extract([d],companies);self.assertEqual(f['parent_cik']['value'],'2');self.assertEqual(f['distribution_ratio']['value'],'one share for every five shares');self.assertEqual(f['ticker']['value'],'FIX');self.assertTrue(f['us_listing']['value'])
  self.assertTrue(f['parent_cik']['sources'][0]['identity_source'])
 def test_form_index_folder_and_supporting_document_all_read(self):
  import tempfile
  r={'cik':'1','form':'10-12B','date':'2025-01-01','accession':'0000000001-25-000001'}
  accession,folder,index=s.filing_url(r);calls=[]
  class Client:
   def text(self,url):calls.append(url);return '<table class="tableFile"><tr><td>1</td><td>Info</td><td><a href="info.htm">info.htm</a></td><td>EX-99.1</td></tr></table>'
   def json(self,url):calls.append(url);return {'directory':{'item':[{'name':'info.htm'}]}}
   def get(self,url):calls.append(url);return b'<h1>INFORMATION STATEMENT</h1><p>The distribution occurred on January 1, 2026.</p>'
  with tempfile.TemporaryDirectory() as d:
   docs=s.read_filing(Client(),r,Path(d))
  self.assertEqual(calls,[index,folder+'index.json',folder+'info.htm']);self.assertIn('INFORMATION STATEMENT',docs[0]['text'])
 def test_parent_other_child_and_pre_distribution_forms_not_evidence(self):
  r=row();r['parent_distribution']=None;r['trading_evidence']=None
  p=s.document('8-K','2','2026-01-02','p','fixture','On January 1, 2026, Parent fixture completed the distribution of Different fixture shares.')
  q=s.document('4','1','2025-12-01','q','fixture','Ownership');s.establish_events(r,[p],[q]);self.assertIsNone(r['parent_distribution']);self.assertIsNone(r['trading_evidence'])
 def test_no_when_issued_symbol_and_incomplete_first_close(self):
  for ticker in ['FIX-WI','FIX.WI']:
   with self.assertRaises(PriceDataError):first_close_after(ticker,'2026-01-02')
  sessions=[Session(date(2026,1,5),datetime.fromisoformat('2026-01-05T16:00:00-05:00'))]
  with self.assertRaises(PriceDataError):first_close_after('FIX','2026-01-02',session_reader=lambda c,n:(sessions,c),now=datetime.fromisoformat('2026-01-05T15:00:00-05:00'))
 def test_invalid_weights_and_missing_date_still_unranked_with_all_weights_zero(self):
  f=s.default_factors();f['factors']['market_cap']['weight']=-1
  with self.assertRaises(ValueError):s.validate_factors(f)
  f=s.default_factors()
  for factor in f['factors'].values():factor['weight']=0
  r=row();r['facts']['record_date']=None
  self.assertTrue(s.screen([r],date(2026,1,1),date(2026,2,1),f)['unranked'])

class EvidenceEdges(unittest.TestCase):
 def test_cert_is_listing_only_and_post_distribution_form4_proxy(self):
  r=row();r['trading_evidence']=None;r['listing_evidence']=None
  cert=s.document('CERT','1','2025-12-28','c','fixture','The exchange certifies that the common shares have been approved for listing.')
  s.establish_events(r,[],[cert]);self.assertTrue(r['listing_evidence']);self.assertIsNone(r['trading_evidence'])
  s.establish_events(r,[],[s.document('4','1','2026-01-05','o','fixture','Ownership')]);self.assertEqual(r['trading_evidence']['value'],'2026-01-05')
 def test_ambiguous_ownership_and_same_day_price_not_used(self):
  d=s.document('10-12B','1','2025-12-01','x','fixture','Directors and executive officers as a group own 12% before and 15% after the transaction.')
  self.assertIsNone(s.extract([d],{})['insider_percent'])
  sessions=[Session(date(2026,1,2),datetime.fromisoformat('2026-01-02T16:00:00-05:00')),Session(date(2026,1,5),datetime.fromisoformat('2026-01-05T16:00:00-05:00'))]
  with self.assertRaises(PriceDataError):first_close_after('FIX','2026-01-02',session_reader=lambda c,n:(sessions,c),price_reader=lambda *a:({date(2026,1,2):'77'},'fixture'),now=datetime.fromisoformat('2026-01-06T12:00:00-05:00'))
 def test_window_days_and_directions_are_editable(self):
  r=row();f=s.default_factors();f['window_days']=10
  self.assertFalse(s.screen([r],date(2026,1,1),date(2026,1,12),f)['ranked'])
  rows=[row('1','100'),row('2','200')];f=s.default_factors();f['factors']['market_cap']['direction']='higher'
  out=s.screen(rows,date(2026,1,1),date(2026,2,1),f)
  self.assertEqual(out['ranked'][0]['cik'],'2')
 def test_missing_price_date_and_nonpositive_shares_stay_unranked(self):
  for change in ['date','shares']:
   r=row()
   if change=='date':r['first_price'].pop('trading_date')
   else:r['facts']['shares_at_separation']=fact('0')
   out=s.screen([r],date(2026,1,1),date(2026,2,1),s.default_factors());self.assertTrue(out['unranked'])
 def test_replay_registry_creates_unique_reports_and_preserves_input(self):
  import tempfile,json,contextlib,io
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp);r=row(day=(date.today()-s.timedelta(days=5)).isoformat())
   f=p/'registry.json';original=json.dumps({'names':[r],'edgar_index_date':'fixture','warnings':[]});f.write_text(original)
   for _ in range(2):
    with contextlib.redirect_stdout(io.StringIO()):s.main([r['facts']['distribution_date']['value'],'--registry-input',str(f),'--output',str(p/'runs')])
   self.assertEqual(f.read_text(),original);reports=list((p/'runs').glob('*/report.md'));self.assertEqual(len(reports),2)
   self.assertTrue(all(f.read_text().endswith('screens, not recommendations\n') for f in reports))

class ReplayInvariant(unittest.TestCase):
 def test_replay_keeps_saved_asof_and_missing_awards_not_boolean_guessed(self):
  import tempfile,json,contextlib,io
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp);f=p/'registry.json';f.write_text(json.dumps({'names':[row()],'asof':'2026-02-01','edgar_index_date':'2026-01-31'}))
   with contextlib.redirect_stdout(io.StringIO()):s.main(['2026-01-01','--registry-input',str(f),'--output',str(p/'runs')])
   out=json.loads(next((p/'runs').glob('*/screen.json')).read_text());self.assertEqual(len(out['ranked']),1)
  r=row(awards='unknown');out=s.screen([r],date(2026,1,1),date(2026,2,1),s.default_factors());self.assertTrue(out['unranked'])

class LaterEvidence(unittest.TestCase):
 def test_later_announced_parent_distribution_rescues_watch_not_trading(self):
  r=row();r['parent_distribution']=None;r['trading_evidence']=None;r['information_statement']=False
  p=s.document('8-K','2','2026-01-02','p','fixture','Parent fixture will distribute Fixture 1 shares on January 10, 2026.')
  s.establish_events(r,[p],[])
  self.assertIsNotNone(r['parent_distribution']);self.assertIsNone(s.drop_reason(r))
  self.assertEqual(s.stage(r,date(2026,1,5),90),'registered')
 def test_failed_inspection_does_not_prove_absence(self):
  r=row();r['information_statement']=None;r['inspection_complete']=False;r['inspection_error']='missing document';r['parent_distribution']=None
  self.assertIsNone(s.drop_reason(r))

class ReportAndPriceEdges(unittest.TestCase):
 def test_price_not_after_distribution_is_missing_and_window_is_printed(self):
  r=row();r['first_price']['trading_date']='2026-01-01'
  o=s.screen([r],date(2026,1,1),date(2026,2,1),s.default_factors());self.assertTrue(o['unranked'])
  f=s.default_factors();f['window_days']=45
  o=s.screen([row()],date(2026,1,1),date(2026,2,1),f)
  self.assertIn('days 1 through 45',s.render(o,'2026-02-01','2026-01-02','2026-01-31',[]))

class ParentIdentity(unittest.TestCase):
 def test_parent_identity_not_lost_when_child_is_also_named(self):
  companies={'1':{'name':'Fixture 1','source':{}},'2':{'name':'Parent fixture','source':{'document':'identity.json','quote':'CIK 2 Parent fixture','section':'identity'}}}
  d=s.document('10-12B','1','2025-01-01','x','fixture','Parent fixture will distribute Fixture 1 shares.')
  f=s.extract([d],companies);self.assertEqual(f['parent_cik']['value'],'2')
  self.assertIn('identity.json',s.citation(f['parent_cik']))
  unrelated=s.document('10-12B','1','2025-01-01','x','fixture','We will distribute our shares. Parent fixture is a competitor.')
  self.assertIsNone(s.extract([unrelated],companies)['parent_cik'])

class ParentMatchingPerformance(unittest.TestCase):
 def test_large_company_list_only_runs_full_regex_for_literal_candidates(self):
  import re
  from unittest.mock import patch
  companies={str(i+10):{'name':f'Synthetic Issuer {i:05d} Holdings Inc.','source':{'document':f'identity/{i}'}} for i in range(12000)}
  companies['2']={'name':'Fixture Parent (A+B), Inc.','source':{'document':'identity/parent'}}
  text='\n'.join(['The distribution remains subject to approval.']*5+['fIxTuRe PaReNt (a+b), iNc. will distribute shares.'])
  doc=s.document('10-12B','1','2026-01-01','performance-accession','fixture',text)
  original=re.search;parent_calls=[]
  def observed(pattern,*args,**kwargs):
   if isinstance(pattern,str) and pattern.startswith(r'(?<!\w)'):parent_calls.append(pattern)
   return original(pattern,*args,**kwargs)
  with patch.object(s.re,'search',side_effect=observed):result=s.extract([doc],companies)
  self.assertEqual(result['parent_cik']['value'],'2')
  self.assertEqual(result['parent_name']['value'],companies['2']['name'])
  source=result['parent_cik']['sources'][0]
  self.assertEqual(source['quote'],'fIxTuRe PaReNt (a+b), iNc. will distribute shares.')
  self.assertEqual(source['filing'],'performance-accession');self.assertEqual(source['line'],6)
  self.assertEqual(source['identity_source'],companies['2']['source'])
  self.assertLessEqual(len(parent_calls),2,'Nonmatching companies must not build/search a full regex for each paragraph.')

 def test_matching_results_equal_original_rules_including_ambiguity(self):
  import re
  companies={'1':{'name':'Child Fixture','source':{}},'2':{'name':'Iris Parent (A+B)','source':{'document':'parent'}},
    '3':{'name':'Other Parent','source':{'document':'other'}},'4':{'name':'Élan Parent','source':{'document':'unicode'}}}
  samples=['IRIS PARENT (A+B) will distribute shares.',
    'XIRIS PARENT (A+B) will distribute shares.',
    'Iris Parent (A+B) is a competitor; we will distribute shares.',
    'Child Fixture will distribute shares.',
    'Iris Parent (A+B) distributed shares. Other Parent will distribute shares.',
    'ırıs Parent (A+B) completed the distribution.',
    'İRİS Parent (A+B) completed the spin-off.',
    'ÉLAN PARENT distributed shares.']
  for text in samples:
   with self.subTest(text=text):
    expected=[cik for cik,c in companies.items() if cik!='1' and re.search(r'(?<!\w)'+re.escape(c['name'])+r'\s+(?:will distribute|distributed|completed the (?:distribution|spin-off))\b',text,re.I)]
    result=s.extract([s.document('10-12B','1','2026-01-01','a','fixture',text)],companies)
    actual=result['parent_cik']['value'] if result['parent_cik'] else None
    self.assertEqual(actual,expected[0] if len(expected)==1 else None)
  companies['5']=dict(companies['2'])
  result=s.extract([s.document('10-12B','1','2026-01-01','a','fixture',samples[0])],companies)
  self.assertIsNone(result['parent_cik']) # Identical names at two CIKs stay ambiguous.

class DiscoveryMemory(unittest.TestCase):
 def test_streams_unrelated_forms_preserving_index_date_and_old_registrations(self):
  from unittest.mock import patch
  import tracemalloc
  # Construct input before tracing: the test measures retained parsed rows, not
  # the unavoidable source string. Only one Form 10 among 50,000 other filings.
  text=''.join(f'{i+10}|Fixture|8-K|2026-01-30|edgar/data/{i+10}/x.txt\n' for i in range(50000))
  text+='2|Parent fixture|CERT|2026-01-31|edgar/data/2/y.txt\n1|Child fixture|10-12B/A|2026-01-01|edgar/data/1/z.txt\n'
  client=type('Client',(),{'text':lambda self,url:text})()
  tracemalloc.start()
  try:
   with patch.object(s,'index_range',return_value=iter(['fixture'])):
    grouped,index_day,warnings=s.discover_registrations(client,date(1994,1,1),date(2026,2,1))
   _,peak=tracemalloc.get_traced_memory()
  finally:tracemalloc.stop()
  self.assertEqual(list(grouped),['1']);self.assertEqual(index_day,'2026-01-31');self.assertEqual(warnings,[])
  self.assertEqual(grouped['1'][0]['date'],'2026-01-01')
  self.assertLess(peak,3_000_000,'Do not retain/split all unrelated filing rows in memory.')
 def test_index_errors_and_future_rows_remain_visible(self):
  from unittest.mock import patch
  client=type('Client',(),{'text':lambda self,url: (_ for _ in ()).throw(ValueError('fixture unavailable'))})()
  with patch.object(s,'index_range',return_value=iter(['fixture'])):
   groups,day,warnings=s.discover_registrations(client,date(1994,1,1),date(2026,1,1))
  self.assertEqual(groups,{});self.assertEqual(day,'missing');self.assertIn('fixture unavailable',warnings[0])

class CachedDiagnostic(unittest.TestCase):
 def test_cache_only_client_never_fetches_missing(self):
  import tempfile,json,hashlib
  from spinoff_seeker.diagnose_cik import SavedClient
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'edgar_cache';p.mkdir();url='https://www.sec.gov/fixture';key=hashlib.sha256(url.encode()).hexdigest()
   (p/key).write_bytes(b'saved');(p/'manifest.json').write_text(json.dumps([{'url':url,'cache_key':key}]))
   client=SavedClient(Path(d));self.assertEqual(client.get(url),b'saved')
   with self.assertRaisesRegex(ValueError,'no network request made'):client.get(url+'/missing')

class DiagnosticSelection(unittest.TestCase):
 def test_one_cik_and_last_filing_limit(self):
  import tempfile,json,hashlib
  from spinoff_seeker.diagnose_cik import cached_filings
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);cache=root/'edgar_cache';cache.mkdir();manifest=[]
   html=b'<div class="infoHead">Filing Date</div><div class="info">2026-01-01</div><table class="tableFile"><tr><td>1</td><td>Report</td><td><a href="report.htm">report.htm</a></td><td>8-K</td></tr></table>'
   for cik,number in [(1,1),(2,2),(1,3)]:
    acc=f'0000000001-26-{number:06d}';url=f'https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace("-","")}/{acc}-index.html';key=hashlib.sha256(url.encode()).hexdigest()
    (cache/key).write_bytes(html);manifest.append({'url':url,'cache_key':key})
   (cache/'manifest.json').write_text(json.dumps(manifest));rows=cached_filings(root,1,1)
   self.assertEqual(len(rows),1);self.assertEqual(rows[0]['cik'],'1');self.assertEqual(rows[0]['accession'],'0000000001-26-000003')

class FollowupScope(unittest.TestCase):
 def test_old_registration_recent_distribution_and_old_pending_support_survive(self):
  start=date(2025,11,10);asof=date(2026,11,12)
  entries=[{'form':'8-K','date':'2017-01-01','accession':'old'}, {'form':'8-K','date':'2026-01-01','accession':'recent'}, {'form':'CERT','date':'2016-01-01','accession':'cert'}]
  r=row();r['registration_date']='2010-01-01';r['facts']['distribution_date']=fact('2026-01-01')
  kept,skipped=s.select_followups(entries,r,start,asof,[{'referenced_accessions':['old']}])
  self.assertEqual({e['accession'] for e in kept},{'old','recent','cert'})
  r['information_statement']=False;r['facts']['distribution_date']=None;r['facts']['parent_cik']=None
  kept,skipped=s.select_followups(entries,r,start,asof,[])
  self.assertEqual({e['accession'] for e in kept},{'recent','cert'});self.assertEqual(skipped[0]['accession'],'old')
  kept,_=s.select_followups(entries,r,start,asof,[{'referenced_accessions':['old']}])
  self.assertIn('old',[e['accession'] for e in kept])
 def test_pending_undated_information_statement_does_not_expand_to_all_history(self):
  r=row();r['registration_date']='2010-01-01';r['facts']['distribution_date']=None
  kept,_=s.select_followups([{'form':'8-K','date':'2015-01-01','accession':'a'}],r,date(2025,1,1),date(2026,1,1),[])
  self.assertEqual(len(kept),0)
 def test_exhibits_information_statement_and_recent_distribution_not_dropped(self):
  from unittest.mock import Mock
  import tempfile
  r={'cik':'1','form':'8-K','date':'2026-01-01','accession':'0000000001-26-000001'}
  folder=s.filing_url(r)[1]
  class C:
   def __init__(self,spin):self.spin=spin;self.fetched=[]
   def text(self,url):return '<table class="tableFile">'+''.join(f'<tr><td>1</td><td>Exhibit</td><td><a href="{n}">{n}</a></td><td>{k}</td></tr>' for n,k in [('main.htm','8-K'),('release.htm','EX-99.1'),('contract.htm','EX-10.1')])+'</table>'
   def json(self,url):return {'directory':{'item':[{'name':n} for n in ['main.htm','release.htm','contract.htm']]}}
   def get(self,url):
    self.fetched.append(url)
    return ('<p>'+('The spin-off distribution is described in Exhibit 10.1.' if self.spin and url.endswith('release.htm') else 'Quarterly financial results.')+'</p>').encode()
  with tempfile.TemporaryDirectory() as d:
   c=C(False);docs=s.read_filing(c,r,Path(d));self.assertEqual(len(docs),2);self.assertNotIn(folder+'contract.htm',c.fetched)
  with tempfile.TemporaryDirectory() as d:
   c=C(True);docs=s.read_filing(c,r,Path(d));self.assertEqual(len(docs),3)
 def test_primary_registration_and_information_statement_always_read(self):
  self.assertTrue(s.base_document('10-12B/A','10-12B/A'))
  self.assertTrue(s.base_document('10-12B/A','EX-99.1'))
  self.assertTrue(s.base_document('8-K','EX-99.2'))

class SharedCacheProgress(unittest.TestCase):
 def test_reuse_records_cache_hit_and_download_separately(self):
  import tempfile,json,hashlib
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);old=root/'old';old.mkdir();url='https://www.sec.gov/fixture';key=hashlib.sha256(url.encode()).hexdigest();(old/key).write_bytes(b'saved')
   (old/'manifest.json').write_text(json.dumps([{'url':url,'cache_key':key,'sha256':hashlib.sha256(b'saved').hexdigest()}]))
   get=__import__('unittest.mock',fromlist=['Mock']).Mock(return_value=type('R',(),{'status_code':200,'headers':{},'content':b'new'})())
   c=s.SecClient('Fixture test@example.invalid',root/'new',get=get,cache_from=old)
   self.assertEqual(c.get(url),b'saved');get.assert_not_called()
   self.assertEqual(c.get(url+'/new'),b'new')
   self.assertEqual(c.counts['cache_hits'],1);self.assertEqual(c.counts['downloads'],1)
   self.assertTrue((root/'progress.json').exists())

class SupportingReferenceClosure(unittest.TestCase):
 def test_nodash_reference_preserved_and_known_parent_keeps_historical_support(self):
  self.assertIn('0000000002-24-000003',s.filing_references(b'<p>Information statement: <a href="/Archives/edgar/data/2/000000000224000003/report.htm">support</a></p>'))
  r=row();r['registration_date']='2010-01-01';r['information_statement']=False;r['facts']['distribution_date']=None
  kept,_=s.select_followups([{'form':'8-K','date':'2024-01-01','accession':'parent-announcement'}],r,date(2025,11,10),date(2026,11,12),[{'referenced_accessions':['parent-announcement']}])
  self.assertEqual(len(kept),1)

class MetadataRefresh(unittest.TestCase):
 def test_fresh_metadata_is_downloaded_once_per_run_then_local_cache_wins(self):
  import tempfile,hashlib,json
  from unittest.mock import Mock
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);old=root/'old';old.mkdir();url='https://data.sec.gov/submissions/CIK0000000001.json'
   (old/hashlib.sha256(url.encode()).hexdigest()).write_bytes(b'old')
   get=Mock(return_value=type('R',(),{'status_code':200,'headers':{},'content':b'fresh'})())
   c=s.SecClient('Fixture test@example.invalid',root/'new',get=get,cache_from=old,refresh_latest=True)
   self.assertEqual(c.get(url),b'fresh');self.assertEqual(c.get(url),b'fresh');self.assertEqual(get.call_count,1)
 def test_old_completed_distribution_does_not_force_all_past_8ks(self):
  r=row(day='2018-01-01');r['registration_date']='2010-01-01'
  kept,skipped=s.select_followups([{'form':'8-K','date':'2019-01-01','accession':'old'},{'form':'8-K','date':'2026-01-01','accession':'recent'}],r,date(2025,1,1),date(2026,2,1),[])
  self.assertEqual([x['accession'] for x in kept],['recent']);self.assertEqual(len(skipped),1)

class ExhibitIndexEvidence(unittest.TestCase):
 def test_index_separation_description_prevents_supporting_exhibit_skip(self):
  import tempfile
  r={'cik':'1','form':'8-K','date':'2026-01-01','accession':'0000000001-26-000001'}
  class C:
   def text(self,url):return '<table class="tableFile"><tr><td>1</td><td>Report</td><td><a href="main.htm">main.htm</a></td><td>8-K</td></tr><tr><td>2</td><td>Separation and Distribution Agreement</td><td><a href="agreement.htm">agreement.htm</a></td><td>EX-2.1</td></tr></table>'
   def json(self,url):return {'directory':{'item':[{'name':'main.htm'},{'name':'agreement.htm'}]}}
   def get(self,url):return b'<p>Entry into a material agreement.</p>' if url.endswith('main.htm') else b'<p>Distribution evidence.</p>'
  with tempfile.TemporaryDirectory() as d:self.assertEqual(len(s.read_filing(C(),r,Path(d))),2)
 def test_distributed_shares_is_a_separation_cue(self):
  self.assertTrue(s.spin_context('The issuer distributed shares of the new business.'))

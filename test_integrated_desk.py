"""Offline integration tests for one-folder ordering, hook coverage and replay."""
import contextlib,io,json,shutil,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from copy import deepcopy
from integrated_desk.pipeline import Desk,PartFailure,compose
from integrated_desk.storage import SharedSEC,iter_names,put,digest
from integrated_desk import parts,worksheet
from test_equity_desk import fixture
from equity_desk import extract_facts
from desk_verifier import marker

URL='https://www.sec.gov/Archives/edgar/data/1/000000000126000001/filing.htm'
def issuer(ticker='TEST'):
 return {'cik':'1','name':'Fixture Issuer','stage':'in its window','facts':{'ticker':{'value':ticker},'distribution_date':{'value':'2026-11-01'},'record_date':{'value':'2026-10-20'}},'scores':{}}

def team_files(folder,ticker='TEST'):
 folder.mkdir(parents=True,exist_ok=True);raw=fixture();raw['cik']=1
 raw['facts']['us-gaap']['Depreciation']={'units':{'USD':[{'val':5,'start':'2025-01-01','end':'2025-12-31','form':'10-K','accn':'0000000001-26-000001'}]}}
 facts=extract_facts(raw,'0000000001');row=facts['concepts']['revenue']['current']
 entry={'id':'N00001','kind':'number','display':'120','value':'120','claim':'Revenue in USD for the selected annual period.','source':{'kind':'tag','entity':'subject','tag':row['tag'],'period_start':row['start'],'period_end':row['end'],'filing':row['accn'],'unit':'USD'}}
 report='Filings read: 10-K 0000000001-26-000001\nRun time: fixed fixture\n\nRevenue: 120'+marker(entry)+'\n'
 (folder/'report.md').write_text(report);(folder/'verified_report.md').write_text('Filings read: 10-K 0000000001-26-000001\n\nVerified revenue: 120 USD.\n')
 put(folder/'facts.json',facts);put(folder/'companyfacts_raw.json',raw)
 put(folder/'company.json',{'ticker':ticker,'title':'Fixture Issuer','cik':'0000000001','cik_str':1})
 put(folder/'verification_facts.json',{'documents':{'10-K':'0000000001-26-000001'}})
 (folder/'10-K.txt').write_text('Fixture saved filing.\n')
 put(folder/'run_status.json',{'status':'passed','semantic_completed':True,'number_count':1})
 put(folder/'verifier_output.json',{'semantic_completed':True,'marks':[{'id':'N00001','mark':'correct'}]})

def local_packet(folder,ticker='TEST',include_document=True):
 from sec_reuse import build_manifest
 folder.mkdir(parents=True,exist_ok=True)
 put(folder/'company.json',{'ticker':ticker,'title':'Fixture Issuer','cik':'0000000001','cik_str':1})
 put(folder/'filings.json',[])
 put(folder/'companyfacts_raw.json',{'cik':1})
 if include_document:
  (folder/'filing.htm').write_bytes(b'public filing')
  put(folder/'filing_files.json',{URL:'filing.htm'})
  build_manifest(folder)
 return folder


class FakeParts:
 skill_output=staticmethod(parts.skill_output)
 def __init__(self,empty=False,fail=False):self.empty=empty;self.fail=fail;self.events=[]
 def latest_registry(self,project):return None
 def candidate(self,path,ticker,cik=None):self.events.append('registry');return None
 def saved_seeker(self,root,*args):
  self.events.append('seeker')
  row=issuer()
  put(Path(root)/'seeker/screen.json',{'ranked':[] if self.empty else [row]})
  put(Path(root)/'seeker/run_status.json',{'asof':'2026-11-19'})
  (Path(root)/'seeker/report.md').write_text('Latest fixture screen.\n')
  return None if self.empty else row
 def team(self,root,shared,ticker,*args):
  self.events.append('team');shared.get(URL,'team')
  if self.fail:raise ValueError('fixture team failure')
  team_files(Path(root)/'team',ticker);shared.filing('0000000001-26-000001','10-K','1','team',URL)
 def import_team(self,root,source,shared,ticker):
  self.events.append('team-import');shutil.copytree(source,Path(root)/'team',dirs_exist_ok=True);shared.filing('0000000001-26-000001','10-K','1','team',URL)

class DeskTests(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name)
 def tearDown(self):self.tmp.cleanup()
 def run_desk(self,target='TEST',backend=None,include_document=True):
  desk=Desk(self.p/'runs',backend=backend or FakeParts())
  packet=local_packet(self.p/f'packet_{include_document}',include_document=include_document)
  with patch('requests.get',side_effect=AssertionError('No SEC HTTP')),contextlib.redirect_stdout(io.StringIO()):
   folder=desk.execute(target,registry=self.p/'registry.json' if target=='screen' else None,reuse=packet)
  return desk,folder
 def test_screen_order_local_inputs_one_folder_and_hook_every_output(self):
  backend=FakeParts();desk,folder=self.run_desk('screen',backend)
  self.assertEqual(backend.events,['seeker','team']);self.assertEqual(desk.order,['Inputs','Seeker','Selection','SEC inputs','Skill','Team','Worksheet','Final'])
  self.assertEqual(desk.shared.downloads,0);self.assertTrue(folder.name.startswith('TEST_'))
  self.assertFalse(any(p.name.startswith('SCREEN_') for p in folder.parent.iterdir()))
  self.assertTrue((folder/'team/facts.json').exists());self.assertTrue((folder/'worksheet/worksheet.md').exists())
  status = json.loads((folder/'status.json').read_text())
  self.assertEqual(status['client_view'], 'withheld')
  self.assertIn('per_share_value', status['decision_blockers'])
  self.assertIn('reference_close', status['decision_blockers'])
  self.assertEqual(json.loads((folder/'team/worksheet_input.json').read_text())['verified_report'],'verified_report.md')
  final=(folder/'final_report.md').read_text();self.assertLess(final.index('Verified revenue'),final.index('## Worksheet'))
  self.assertIn('0000000001-26-000001',final.splitlines()[0])
  receipts={r['path']:r['sha256'] for r in json.loads((folder/'.desk_audit/hook_receipts.json').read_text())}
  for p in folder.rglob('*'):
   if p.is_file() and '.desk_audit' not in p.relative_to(folder).parts:self.assertEqual(receipts[p.relative_to(folder).as_posix()],digest(p))
  for log in (folder/'logs').glob('*.log'):self.assertIn('elapsed seconds:',log.read_text().splitlines()[-1])
 def test_fresh_run_reuses_prior_filing_when_local_packet_has_no_document(self):
  _,first=self.run_desk()
  desk,second=self.run_desk(include_document=False)
  self.assertEqual(desk.shared.downloads,0)
  first_index=json.loads((first/'sec_cache/index.json').read_text())
  second_index=json.loads((second/'sec_cache/index.json').read_text())
  self.assertEqual(second_index[URL]['sha256'],first_index[URL]['sha256'])
  self.assertEqual(second_index[URL]['origin'],'validated archive from prior run')

 def test_corrupt_prior_filing_is_refetched_from_edgar(self):
  import requests
  _,first=self.run_desk()
  index=json.loads((first/'sec_cache/index.json').read_text())
  (first/'sec_cache'/index[URL]['file']).write_bytes(b'changed')
  response=requests.Response();response.status_code=200;response._content=b'public filing'
  desk=Desk(self.p/'runs',backend=FakeParts(),ua='Tester test@example.com')
  packet=local_packet(self.p/'no_document',include_document=False)
  with patch('requests.get',return_value=response) as get,contextlib.redirect_stdout(io.StringIO()):
   folder=desk.execute('TEST',reuse=packet)
  self.assertEqual([call.args[0] for call in get.call_args_list],[URL])
  self.assertEqual(json.loads((folder/'sec_cache/index.json').read_text())[URL]['origin'],'SEC download')
  self.assertTrue((folder/'final_report.md').is_file())

 def test_explicit_missing_packet_stops_in_inputs(self):
  desk=Desk(self.p/'runs',backend=FakeParts())
  with patch('requests.get',side_effect=AssertionError('No SEC HTTP')),contextlib.redirect_stdout(io.StringIO()),self.assertRaisesRegex(PartFailure,'Local SEC packet missing for NEW') as result:
   desk.execute('NEW',reuse=self.p/'absent')
  self.assertEqual(result.exception.part,'Inputs')
  self.assertEqual(desk.shared.downloads,0)

 def test_unseen_ticker_can_run_using_default_local_packet(self):
  local_packet(self.p/'sec_inputs/NEW',ticker='NEW')
  desk=Desk(self.p/'runs',backend=FakeParts())
  with patch('integrated_desk.pipeline.PROJECT',self.p),patch('requests.get',side_effect=AssertionError('No SEC HTTP')),contextlib.redirect_stdout(io.StringIO()):
   factors=self.p/'spinoff_seeker/factors.json'
   factors.parent.mkdir()
   source=Path(__file__).parent
   shutil.copyfile(source/'spinoff_seeker/factors.json',factors)
   shutil.copyfile(source/'worksheet_rules.json',self.p/'worksheet_rules.json')
   folder=desk.execute('NEW')
  self.assertTrue((folder/'final_report.md').is_file())
  self.assertEqual(desk.shared.downloads,0)

 def test_unseen_ticker_uses_edgar_by_default_without_packet(self):
  import requests
  mapping_url='https://www.sec.gov/files/company_tickers.json'
  responses={mapping_url:json.dumps({'0':{'ticker':'NEW','title':'Fixture Issuer','cik_str':1}}).encode(),
             URL:b'public filing'}
  def get(url,**kwargs):
   self.assertEqual(kwargs['headers']['User-Agent'],'Tester test@example.com')
   response=requests.Response();response.status_code=200;response._content=responses[url]
   return response
  desk=Desk(self.p/'runs',backend=FakeParts(),ua='Tester test@example.com')
  with patch('requests.get',side_effect=get) as request,patch('integrated_desk.storage.time.sleep'),contextlib.redirect_stdout(io.StringIO()):
   folder=desk.execute('NEW')
  self.assertEqual([call.args[0] for call in request.call_args_list],[mapping_url,URL])
  self.assertEqual(json.loads((folder/'sec_cache/index.json').read_text())[URL]['origin'],'SEC download')
  self.assertEqual(json.loads((folder/'inputs/desk_input.json').read_text())['sec_source'],'live_edgar')
  self.assertTrue((folder/'final_report.md').is_file())

 def test_unknown_ticker_spinoff_not_applicable_but_team_and_worksheet_run(self):
  _,folder=self.run_desk();self.assertIsNone(json.loads((folder/'inputs/spinoff.json').read_text()))
  self.assertIn('not applicable',(folder/'final_report.md').read_text());self.assertTrue((folder/'team/verified_report.md').exists())

 def test_review_failure_publishes_only_reproducible_facts_and_replays(self):
  backend=FakeParts()
  def team(root,shared,ticker,*args):
   folder=Path(root)/'team'
   backend_team(root,shared,ticker,*args)
   raw=(folder/'companyfacts_raw.json').read_bytes()
   url='https://data.sec.gov/api/xbrl/companyfacts/CIK0000000001.json'
   # Supply the same raw evidence through the packet for this fixture.
   self.assertEqual(json.loads(shared.get(url)),json.loads(raw))
   status={'status':'needs_review','semantic_completed':True,'unresolved_numbers':1}
   put(folder/'run_status.json',status)
   (folder/'verified_report.md').write_text('Unsupported draft claim: BUY.')
   parts.complete_team_report(root,status)
  backend_team=backend.team
  backend.team=team
  packet=local_packet(self.p/'packet')
  team_files(self.p/'fixture')
  shutil.copyfile(self.p/'fixture/companyfacts_raw.json',packet/'companyfacts_raw.json')
  desk=Desk(self.p/'runs',backend=backend)
  with patch('requests.get',side_effect=AssertionError('No network')),contextlib.redirect_stdout(io.StringIO()):
   folder=desk.execute('TEST',reuse=packet)
   replay=Desk(self.p/'replay').replay(folder)
  final=(folder/'final_report.md').read_text()
  self.assertEqual(json.loads((folder/'status.json').read_text())['status'],'completed_with_limitations')
  self.assertIn('Completed with limitations',final)
  self.assertIn('| Revenue | Current (annual) | 120 | USD |',final)
  self.assertIn('## Worksheet',final)
  self.assertNotIn('BUY',final)
  self.assertEqual(final,(replay/'final_report.md').read_text())
  data=json.loads((folder/'team/facts.json').read_text())
  data['concepts']['revenue']['current']['val']=999
  put(folder/'team/facts.json',data)
  with self.assertRaisesRegex(ValueError,'differ from the source-backed SEC extraction'):
   compose(folder)

 def test_revenue_comparison_keeps_rows_in_their_own_reporting_windows(self):
  from integrated_desk.evidence_report import revenue_period_comparison
  from quarterly_evidence import QUARTER_IDS
  from test_quarterly_mode import QuarterlyModeTests

  quarterly = QuarterlyModeTests().facts()
  release = dict(zip(QUARTER_IDS, [
   {'period_end': '2026-12-31', 'unit': 'USD millions', 'line': 19},
   {'period_end': '2025-12-31', 'unit': 'USD millions'},
   {},
   {'value': '6.5'},
  ]))
  report = '\n'.join(revenue_period_comparison(release, URL, quarterly))
  self.assertIn('2026-12-31 | 2025-12-31 | +6.50%', report)
  self.assertIn('2026-10-03 | 2025-09-27 | +20.00%', report)
  release[QUARTER_IDS[0]]['period_end'] = '2026-10-03'
  self.assertEqual(revenue_period_comparison(release, URL, quarterly), [])

 def test_dated_close_is_recorded_before_team_runs(self):
  from datetime import datetime
  cutoff=datetime.fromisoformat('2026-11-24T07:03:22-05:00')
  receipt={'ticker':'TEST','close':'80.25','trading_date':'2026-11-23','adjusted':False}
  desk=Desk(self.p/'dated',backend=FakeParts())
  with patch('requests.get',side_effect=AssertionError('No SEC HTTP')), patch('closing_price.read_close',return_value=receipt) as close, contextlib.redirect_stdout(io.StringIO()):
   folder=desk.execute('TEST',price_cutoff=cutoff,price_calendar='NASDAQ',reuse=local_packet(self.p/'packet'))
  close.assert_called_once_with('TEST',cutoff,calendar_name='NASDAQ')
  self.assertEqual(json.loads((folder/'inputs/closing_price.json').read_text()),receipt)
  self.assertEqual(json.loads((folder/'inputs/desk_input.json').read_text())['price'],80.25)
 def test_empty_screen_does_not_invent_ticker_or_call_team(self):
  backend=FakeParts(empty=True);_,folder=self.run_desk('screen',backend)
  self.assertEqual(backend.events,['seeker']);self.assertFalse((folder/'team').exists())
  self.assertIn('not applicable',(folder/'final_report.md').read_text());self.assertEqual(json.loads((folder/'status.json').read_text())['status'],'empty_screen')
 def test_failure_stops_pipeline_and_preserves_named_error_and_folder(self):
  backend=FakeParts(fail=True);desk=Desk(self.p/'failed',backend=backend)
  with patch('requests.get',side_effect=AssertionError('No SEC HTTP')),contextlib.redirect_stdout(io.StringIO()),self.assertRaises(PartFailure) as caught:desk.execute('TEST',reuse=local_packet(self.p/'packet'))
  self.assertEqual(caught.exception.part,'Team');self.assertIn('fixture team failure',caught.exception.error)
  self.assertTrue((desk.root/'status.json').exists());self.assertFalse((desk.root/'worksheet').exists())
 def test_offline_replay_rebuilds_identical_report_without_any_network(self):
  _,source=self.run_desk();backend=FakeParts();desk=Desk(self.p/'replay',backend=backend)
  with patch('requests.get',side_effect=AssertionError('No network')),contextlib.redirect_stdout(io.StringIO()):target=desk.replay(source)
  self.assertEqual((target/'final_report.md').read_bytes(),(source/'final_report.md').read_bytes())
  self.assertEqual(backend.events,['team-import']);self.assertEqual(desk.order,['Inputs','Team','Worksheet','Final'])
 def test_replay_rejects_tampered_input_without_fetching(self):
  _,source=self.run_desk();(source/'team/facts.json').write_text('{}')
  with self.assertRaisesRegex(ValueError,'Replay input changed'):Desk(self.p/'replay').replay(source)
 def test_hook_rejects_changed_worksheet_and_final_report(self):
  desk,folder=self.run_desk();data=json.loads((folder/'worksheet/worksheet.json').read_text());data['inputs']['after_tax_earnings']='999';put(folder/'worksheet/worksheet.json',data)
  with self.assertRaisesRegex(ValueError,'Worksheet output differs'):desk.hook.scan()
 def test_stream_registry_handles_escaped_braces_and_chunk_boundaries(self):
  p=self.p/'registry.json';rows=[{'name':'text { \\" } '+('x'*100000),'facts':{}},issuer()];put(p,{'names':rows,'asof':'2026-11-19'})
  self.assertEqual(list(iter_names(p)),rows)
 def test_shared_store_rejects_tamper_and_forbids_missing_offline_response(self):
  s=SharedSEC(self.p/'store',offline=True);s.seed(URL,b'original')
  self.assertEqual(s.get(URL,'one'),s.get(URL,'two'))
  (s.folder/s.index[URL]['file']).write_bytes(b'tampered')
  with self.assertRaisesRegex(ValueError,'checksum mismatch'):s.get(URL)
  with self.assertRaisesRegex(ValueError,'Offline desk'):s.get(URL+'missing')
 def test_quarterly_worksheet_never_annualizes_and_missing_stays_unavailable(self):
  folder=self.p/'team';team_files(folder);facts=json.loads((folder/'facts.json').read_text());facts['mode']='quarterly';put(folder/'facts.json',facts)
  rules=json.loads((Path(__file__).parent/'worksheet_rules.json').read_text());data=worksheet.compute(folder,rules,None)
  self.assertEqual(data['calculations'],{});self.assertIn('No annualization',data['unavailable']['owner_cash_flow'])
 def test_annual_worksheet_uses_exact_saved_operands(self):
  folder=self.p/'team';team_files(folder);rules=json.loads((Path(__file__).parent/'worksheet_rules.json').read_text());data=worksheet.compute(folder,rules,None)
  self.assertEqual(data['calculations']['owner_cash_flow']['value'],'9');self.assertEqual(data['calculations']['owner_cash_flow']['arithmetic'],'12 + 5 - 8 = 9')

 def test_worksheet_withholds_value_when_cash_flow_or_units_fail(self):
  folder = self.p / 'team'
  team_files(folder)
  rules = json.loads((Path(__file__).parent / 'worksheet_rules.json').read_text())
  facts = json.loads((folder / 'facts.json').read_text())
  capex = facts['concepts']['capex']['current']
  capex['val'] = 20
  put(folder / 'facts.json', facts)
  negative = worksheet.compute(folder, rules, None)
  self.assertEqual(set(negative['calculations']), {'owner_cash_flow'})
  self.assertEqual(negative['calculations']['owner_cash_flow']['value'], '-3')
  self.assertIn('value_cases', worksheet.decision_blockers(negative))

  capex['unit'] = 'EUR'
  put(folder / 'facts.json', facts)
  mismatch = worksheet.compute(folder, rules, None)
  self.assertEqual(mismatch['calculations'], {})
  self.assertIn('capital_spending', worksheet.decision_blockers(mismatch))

class ArchiveReuseTests(unittest.TestCase):
 def test_cached_archive_needs_no_network_and_corruption_fails(self):
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory)
   previous=SharedSEC(root/'previous',offline=True)
   previous.seed(URL,b'filing')
   current=SharedSEC(root/'current',offline=True,archive_runs=[previous.root])
   self.assertEqual(current.get(URL),b'filing')
   self.assertEqual(current.downloads,0)
   self.assertEqual(current.index[URL]['origin'],'validated archive from prior run')
   (previous.folder/previous.index[URL]['file']).write_bytes(b'changed')
   fresh=SharedSEC(root/'fresh',offline=True,archive_runs=[previous.root])
   with self.assertRaisesRegex(ValueError,'Invalid archived SEC response'):
    fresh.get(URL)


class IntegrationBoundaryTests(unittest.TestCase):
 def test_skill_is_a_saved_file_and_numeric_recomputation_is_rejected(self):
  from test_research_roles import FixtureDesk
  from team_runtime import prepare_bundle,Coordinator
  from research_roles import RESEARCH,check_claim
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);desk=FixtureDesk(p);skill=p/'input_skill.txt';skill.write_text('Spinoff parts: applicable\nScore as of November 1, 2026: 8.0 points.\n');desk.args.skill_output=skill
   errors=[];bundle=prepare_bundle(desk,errors);self.assertEqual(errors,[])
   coordinator=Coordinator(desk,bundle,SimpleNamespace(),errors);packet=coordinator.packet(RESEARCH)
   self.assertEqual(packet['expected_output']['skill_files'][0]['path'],'seeker_output.txt')
   self.assertEqual((p/'seeker_output.txt').read_bytes(),skill.read_bytes())
   rec=bundle.sources['skill:spinoff:L2'];claim={'text':'The saved skill output records a score.','evidence':[{'source_id':rec['source_id'],'quote':rec['quote']}],'calculation_ids':[]}
   self.assertEqual(check_claim(claim,bundle.sources,{rec['source_id']},RESEARCH),[])
   claim['text']='The doubled score is 16.0 points.'
   self.assertTrue(any('cannot recompute' in x for x in check_claim(claim,bundle.sources,{rec['source_id']},RESEARCH)))
 def test_page_calls_same_cli_without_shell_and_rejects_injected_target(self):
  import time
  from lab05_page import Jobs
  with tempfile.TemporaryDirectory() as d:
   jobs=Jobs(d)
   with self.assertRaises(ValueError):jobs.launch('TEST; touch bad')
   process=SimpleNamespace(stdout=iter([]),wait=lambda:1)
   with patch('subprocess.Popen',return_value=process) as popen:
    identifier=jobs.launch('TEST','quarterly')
    for _ in range(50):
     if jobs.get(identifier)['status']!='running':break
     time.sleep(.01)
   args=popen.call_args.args[0];self.assertIn('-X',args);self.assertIn('utf8',args)
   self.assertTrue(any(arg.endswith('/desk.py') for arg in args))
   self.assertIn('TEST',args);self.assertFalse(popen.call_args.kwargs['shell'])
 def test_page_shows_only_a_completed_sealed_saved_report(self):
  from lab05_page import Jobs
  from integrated_desk.storage import digest
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);folder=p/'TEST_saved';folder.mkdir();(folder/'final_report.md').write_text('Saved final report')
   put(folder/'manifest.json',{'status':'completed','final_sha256':digest(folder/'final_report.md')})
   jobs=Jobs(p);job=jobs.latest();self.assertEqual(jobs.report(job['id']),'Saved final report')
   (folder/'final_report.md').write_text('tampered')
   with self.assertRaisesRegex(ValueError,'integrity check'):jobs.report(job['id'])
   with self.assertRaisesRegex(ValueError,'No completed'):jobs.latest()

class OfflineVerifierTests(unittest.TestCase):
 def test_cached_only_verification_needs_no_model_or_tokenizer_and_changed_claim_fails(self):
  from test_desk_verifier import VerifierTests,Replies,atom
  from desk_flow import copy_saved_run
  from desk_verifier import Verifier
  fixture=VerifierTests();fixture.setUp()
  try:
   fixture.report([atom()]);fixture.run_verifier()
   with tempfile.TemporaryDirectory() as d:
    target=copy_saved_run(fixture.folder,Path(d))
    calls=Replies()
    with patch('purdue_api.request_budget',side_effect=AssertionError('Offline cannot fetch tokenizer')),contextlib.redirect_stdout(io.StringIO()):result=Verifier(target,calls,offline=True).run()
    self.assertTrue(result['semantic_completed']);self.assertEqual(calls.counts,{})
    changed=copy_saved_run(fixture.folder,Path(d));(changed/'report.md').write_text((changed/'report.md').read_text().replace('120','121'))
    with patch('purdue_api.request_budget',side_effect=AssertionError('Offline')),contextlib.redirect_stdout(io.StringIO()):failed=Verifier(changed,Replies(),offline=True).run()
    self.assertFalse(failed['semantic_completed']);self.assertEqual(failed['status'],'failed')
  finally:fixture.tearDown()

if __name__=='__main__':unittest.main()

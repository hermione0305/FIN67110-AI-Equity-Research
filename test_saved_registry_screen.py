"""Saved screen selection must use Python ranking without SEC/price retrieval."""
import contextlib,io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from datetime import date
from integrated_desk import parts
from integrated_desk.pipeline import Desk
from integrated_desk.storage import put
from test_integrated_desk import FakeParts,local_packet

class SavedRegistryTests(unittest.TestCase):
 def row(self,cik,ticker,shares):
  def fact(value):return {'value':value,'sources':[]}
  return {'cik':cik,'name':'Fixture issuer '+cik,'registration_date':'2026-01-01','information_statement':True,'inspection_complete':True,'drop_evidence':[],
   'facts':{k:fact(v) for k,v in {'ticker':ticker,'distribution_date':'2026-10-01','record_date':'2026-09-20','parent_cik':'99','us_listing':True,'shares_at_separation':shares,'insider_percent':10,'equity_awards':True}.items()},
   'parent_distribution':{'completed':True},'trading_evidence':{'sources':[]},'first_price':{'close':10,'trading_date':'2026-10-02','source_url':'saved'}}
 def test_saved_ranking_and_empty_pipeline_without_network(self):
  for empty in (False,True):
   with self.subTest(empty=empty),tempfile.TemporaryDirectory() as d:
    p=Path(d);source=p/'registry.json';rows=[] if empty else [self.row('2','SECOND',200),self.row('1','FIRST',100)]
    put(source,{'names':rows,'asof':'2026-11-01','edgar_index_date':'2026-10-31','warnings':['Saved coverage warning.']})
    backend=FakeParts();backend.saved_seeker=parts.saved_seeker
    desk=Desk(p/'runs',backend=backend)
    with patch('requests.get',side_effect=AssertionError('No SEC')),patch('closing_price.first_close_after',side_effect=AssertionError('No prices')),contextlib.redirect_stdout(io.StringIO()) as log:
     # Fake team exercises the selected ticker without a model or filing fetch.
     def team(root,shared,ticker,*args):
      from test_integrated_desk import team_files
      backend.events.append(ticker);team_files(Path(root)/'team',ticker)
     backend.team=team
     folder=desk.execute('screen',registry=source,reuse=local_packet(p/'packet',ticker='FIRST'))
    status=json.loads((folder/'status.json').read_text());self.assertEqual(status['status'],'empty_screen' if empty else 'completed')
    self.assertEqual(backend.events,[] if empty else ['FIRST']);self.assertEqual(desk.order[:3],['Inputs','Seeker','Selection'])
    saved=json.loads((folder/'seeker/run_status.json').read_text());self.assertEqual(saved['downloads'],0);self.assertEqual(saved['asof'],'2026-11-01')
    self.assertIn('Saved coverage warning.',(folder/'seeker/report.md').read_text())
    if empty:self.assertIn('Spinoff parts: not applicable',log.getvalue())

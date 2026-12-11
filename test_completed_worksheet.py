"""Offline coverage for separately filed cash rows and LSEG receipt provenance."""
import json,shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from worksheet_sources import release_cash,market_snapshot,audit_market
from integrated_desk.lab07_hook import verify
from desk_verifier import SavedEvidence
class CompletedWorksheetTests(unittest.TestCase):
 def fixture(self,root):
  (root/'earnings_release_99_1.txt').write_text('CONSOLIDATED BALANCE SHEETS\n(thousands, except per share amounts) | Oct. 31, 2026 | Nov. 1, 2025\nCash and cash equivalents | $ | 20 | $ | 10\nShort-term investments | 3 | 4\n')
  (root/'selected_filings.json').write_text(json.dumps({'8-K':{'accessionNumber':'0000000001-26-000001'}}))
 def test_separate_current_rows_sum_and_units(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);self.fixture(p);r=release_cash(p)
   self.assertEqual((r['cash']['value'],r['short_investments']['value'],r['sum_USD']),('20','3','23000'))
   self.assertEqual(r['end'],'2026-10-31');self.assertEqual(r['caption_line'],2)
 def test_ambiguous_units_or_rows_are_rejected(self):
  for change in ('units','duplicate'):
   with self.subTest(change=change),tempfile.TemporaryDirectory() as d:
    p=Path(d);self.fixture(p);f=p/'earnings_release_99_1.txt';s=f.read_text();f.write_text(s.replace('thousands','millions') if change=='units' else s+'Short-term investments | 9 | 4\n')
    with self.assertRaises(ValueError):release_cash(p)
 def test_original_lseg_timestamp_proxy_retained_and_checked(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);c=p/'cache';c.mkdir();out=p/'out';out.mkdir()
   (c/'lseg_daily_raw.csv').write_text('Date,TRDPRC_1,ACVOL_UNS\n2026-11-20,10,100\n2026-11-23,11,200\n')
   request={'ticker':'TEST','ric':'TEST.O','fields':['TRDPRC_1','ACVOL_UNS'],'adjustments':'unadjusted','retrieved_at':'2026-11-24T17:00:00+00:00','retrieved_at_basis':'Local download timestamp proxy; exact provider time unavailable.'}
   (c/'request.json').write_text(json.dumps(request))
   r=market_snapshot(c,out,'TEST','2026-11-24T07:00:00-05:00',2);self.assertEqual(r['retrieved_at_basis'],request['retrieved_at_basis']);audit_market(out,r,2)
   r['retrieved_at_basis']='Exact retrieval time'
   with self.assertRaisesRegex(ValueError,'proxy basis'):audit_market(out,r,2)
 def test_cash_arithmetic_hook_rejects_seeded_sum(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);self.fixture(p);e=SavedEvidence(p);f={'earnings_release_99_1.txt':'0000000001-26-000001'}
   text='- cash: 20 [source: line|earnings_release_99_1.txt|0000000001-26-000001|3|Balance sheet; USD thousands]\n- investments: 3 [source: line|earnings_release_99_1.txt|0000000001-26-000001|4|Balance sheet; USD thousands]\n- total: 23 [source: calc|total] [arithmetic: 20 + 3 = 23]\n'
   method={'formulas':{'total':'cash + investments'}}
   self.assertEqual(list(verify(text,e,method,{},f)),[])
   self.assertTrue(list(verify(text.replace('total: 23','total: 24'),e,method,{},f)))
if __name__=='__main__':unittest.main()

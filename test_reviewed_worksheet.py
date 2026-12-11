"""Offline checks for carrying a reviewed worksheet and its evidence."""
import json,tempfile,unittest
from pathlib import Path
from integrated_desk.reviewed import ingest,run,validate
from integrated_desk.storage import put

class ReviewedWorksheetTests(unittest.TestCase):
 def fixture(self,p):
  src=p/'source';src.mkdir();root=p/'run';(root/'inputs').mkdir(parents=True)
  put(src/'worksheet_inputs.json',{'ticker':'TEST','filings':{'form10.txt':'0000000001-26-000001'},'filing_urls':{'Form 10 amendment':'https://www.sec.gov/Archives/edgar/data/1/000000000126000001/form10.htm'}})
  (src/'form10.txt').write_text('Revenue | 21 | USD\n');put(src/'facts.json',{})
  put(src/'worksheet_method.json',{});put(src/'worksheet_reader.json',{});(src/'hook-validation.txt').write_text('Prior validation.\n')
  report=p/'reviewed.md';report.write_text('# Reviewed worksheet\n- revenue: 21 [source: line|form10.txt|0000000001-26-000001|1|Revenue]\n')
  return root,src,report
 def test_carry_exactly_and_record_form10(self):
  with tempfile.TemporaryDirectory() as d:
   root,src,report=self.fixture(Path(d));ingest(root,src,report,'TEST');run(root);validate(root)
   self.assertEqual(report.read_bytes(),(root/'worksheet/worksheet.md').read_bytes())
   self.assertEqual(json.loads((root/'filings_read.json').read_text())['0000000001-26-000001']['form'],'Form 10')
   (root/'worksheet/worksheet.md').write_text('Altered')
   with self.assertRaisesRegex(ValueError,'differs'):validate(root)
 def test_wrong_number_or_ticker_is_rejected(self):
  for wrong_ticker in (False,True):
   with self.subTest(wrong_ticker=wrong_ticker),tempfile.TemporaryDirectory() as d:
    root,src,report=self.fixture(Path(d))
    if not wrong_ticker:report.write_text(report.read_text().replace('revenue: 21','revenue: 22'))
    with self.assertRaises(ValueError):ingest(root,src,report,'OTHER' if wrong_ticker else 'TEST')
 def test_final_report_hook_checks_actual_line_and_rejects_seeded_amount(self):
  from integrated_desk.pipeline import compose
  from integrated_desk.hook import check
  with tempfile.TemporaryDirectory() as d:
   root,src,report=self.fixture(Path(d));ingest(root,src,report,'TEST');run(root)
   (root/'team').mkdir();(root/'team/verified_report.md').write_text('Filings read: fixture\n# Verified team\n\nSaved analysis.\n')
   final=root/'final_report.md';final.write_text(compose(root));self.assertEqual(check(final,root)['status'],'passed')
   final.write_text(final.read_text().replace('revenue: 21','revenue: 22'))
   line=next(i for i,s in enumerate(final.read_text().splitlines(),1) if 'revenue: 22' in s)
   with self.assertRaisesRegex(ValueError,rf'final_report.md: refused: line {line}, 22 is not in 0000000001-26-000001, Revenue'):
    check(final,root)
   final.write_text(compose(root));self.assertEqual(check(final,root)['status'],'passed')

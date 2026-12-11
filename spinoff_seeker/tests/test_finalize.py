import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch

class FinalizeTests(unittest.TestCase):
 def test_missing_report_cannot_finalize(self):
  from spinoff_seeker.finalize import finalize
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaisesRegex(ValueError,'report'):
    finalize(Path(d),Path(d)/'output')

 def test_completion_requires_coverage_and_source_checks(self):
  from spinoff_seeker.finalize import disposition
  audit={'checks':{'header':True},'source_errors':[],'prices':[],'retryable_failures':0,'run_status':{'candidates_remaining':0}}
  comparison={'passed':True}
  self.assertEqual(disposition(audit,comparison),'audited_with_coverage_limits')
  audit['run_status']['candidates_remaining']=1
  self.assertEqual(disposition(audit,comparison),'needs_review')
  audit['run_status']['candidates_remaining']=0;audit['source_errors']=[{'error':'Missing source'}]
  self.assertEqual(disposition(audit,comparison),'needs_review')

 def test_zero_weight_replay_uses_identical_registry_and_only_changes_one_weight(self):
  from spinoff_seeker.finalize import zero_weight
  from spinoff_seeker.seeker import default_factors
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);source=p/'source';source.mkdir();(source/'factors.json').write_text(json.dumps(default_factors()))
   (source/'run_input.json').write_text(json.dumps({'start_date':'2025-01-01'}));(source/'registry.json').write_text('{"names":[],"asof":"2026-01-01"}')
   original=(source/'registry.json').read_bytes();calls=[]
   def replay(args):
    calls.append(args);out=Path(args[args.index('--output')+1])/'test';out.mkdir();return 0
   with patch('spinoff_seeker.finalize.run_seeker',side_effect=replay):zero=zero_weight(source,p/'output')
   config=json.loads((p/'output/zero_market_cap_factors.json').read_text());expected=default_factors();expected['factors']['market_cap']['weight']=0
   self.assertEqual(config,expected);self.assertEqual((source/'registry.json').read_bytes(),original)
   self.assertEqual(calls[0][calls[0].index('--registry-input')+1],str(source/'registry.json'))
   self.assertEqual(zero.name,'test')

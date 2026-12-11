"""Saved initial/repair Research packets; deterministic/offline budget checks."""
from copy import deepcopy
import json,socket,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from research_context import select_research_packet
from source_table_context import unpack_source_tables
from purdue_api import request_parameters,request_budget,settings
from team_runtime import SingleCalls

class ResearchContextTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.fixture=json.loads((Path(__file__).parent/'test_fixtures/adi_research_budget_saved.json').read_text())
 def requests(self):
  a=deepcopy(self.fixture['initial']);b=deepcopy(a);b['packet'].update(deepcopy(self.fixture['repair_overrides']));b['schema']=deepcopy(self.fixture['repair_schema']);return a,b
 def budget(self,d,q):return request_budget(request_parameters(d['model'],d['instructions'],q,d['schema'],role='Research Analyst'))
 def test_saved_initial_and_repair_fit_with_full_release_and_exact_sources(self):
  for index,d in enumerate(self.requests(),1):
   with self.subTest(request=index),patch.object(socket.socket,'connect',side_effect=AssertionError('No network')):
    before=deepcopy(d['packet']);self.assertEqual(self.budget(d,before)['estimated_input_tokens'],self.fixture['original_budgets'][str(index)]['estimated_input_tokens'])
    selected,m=select_research_packet(before,lambda q:self.budget(d,q));after=self.budget(d,selected)
    self.assertTrue(after['fits']);self.assertEqual(after['requested_output_tokens'],8192);self.assertEqual(after['safety_margin_tokens'],2048)
    self.assertEqual(selected['context']['release'],before['context']['release']);self.assertEqual(len(selected['context']['release']),408)
    self.assertEqual(selected['context']['skill'],before['context']['skill'])
    for g in ('business','mda'):
     lookup={r['source_id']:r for r in before['context'][g]}
     self.assertTrue(selected['context'][g]);self.assertTrue(all(r==lookup[r['source_id']] for r in selected['context'][g]));self.assertLess(len(selected['context'][g]),len(lookup))
     self.assertTrue(all(key for key in m['topic_coverage'][g].values()))
    self.assertEqual(before,d['packet']);self.assertEqual(selected['task'],before['task'])
    if index==2:self.assertEqual(selected['expected_output']['previous_draft_to_repair'],before['expected_output']['previous_draft_to_repair'])
    again,_=select_research_packet(before,lambda q:self.budget(d,q));self.assertEqual(again,selected)
 def test_repair_keeps_previously_cited_omitted_source_and_feedback(self):
  d=self.requests()[1];initial,m=select_research_packet(d['packet'],lambda q:self.budget(d,q));key=m['groups']['business']['omitted_source_ids'][0]
  row=next(r for r in d['packet']['context']['business'] if r['source_id']==key)
  previous={'parts':[{'title':'Overview','claims':[{'text':'Prior analysis.','evidence':[{'source_id':key,'quote':row['quote']}]}]}]}
  d['packet']['expected_output']['previous_draft_to_repair']=previous
  q,m=select_research_packet(d['packet'],lambda q:self.budget(d,q))
  self.assertIn(row,q['context']['business']);self.assertIn(key,m['repair_cited_ids']);self.assertEqual(q['expected_output']['previous_draft_to_repair'],previous)
 def test_protected_release_or_repair_cannot_fit_stays_blocked(self):
  d=self.requests()[0]
  with self.assertRaisesRegex(ValueError,'request remains blocked'):
   select_research_packet(d['packet'],lambda q:{'fits':False,'requested_output_tokens':8192,'safety_margin_tokens':2048,'context_window':65536})
 def test_real_adapter_preserves_saved_initial_and_repair_packets(self):
  calls=[]
  def complete(**body):
   packet=json.loads(body['messages'][1]['content']);calls.append(packet)
   row=next(r for r in unpack_source_tables(packet)['context']['business'] if r['quote'].strip())
   output={'parts':[{'title':t,'claims':[{'text':'Evidence from the saved filing.','evidence':[{'source_id':row['source_id'],'quote':row['quote']}],'calculation_ids':[]}]} for t in packet['expected_output']['parts']],'metric_ids':[]}
   choice=SimpleNamespace(finish_reason='stop',message=SimpleNamespace(content=json.dumps(output),refusal=None))
   return SimpleNamespace(id='offline-fixture',choices=[choice],model_dump=lambda **kw:{'id':'offline-fixture','choices':[{'finish_reason':'stop','message':{'content':json.dumps(output)}}]})
  client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=complete)))
  with tempfile.TemporaryDirectory() as temp,patch.object(socket.socket,'connect',side_effect=AssertionError('No network')):
   adapter=SingleCalls('placeholder',Path(temp),client=client)
   for i,d in enumerate(self.requests(),1):
    adapter.call('Research Analyst',d['packet'],d['schema'])
    packet=json.loads((Path(temp)/'nodes'/f'research_analyst_{i}_input.json').read_text())['packet'];self.assertEqual(calls[-1],packet)
    self.assertTrue(json.loads((Path(temp)/'nodes'/f'research_analyst_{i}_budget.json').read_text())['fits'])
    self.assertTrue((Path(temp)/'nodes'/f'research_analyst_{i}_full_input.json').exists())
    self.assertEqual(unpack_source_tables(packet),d['packet'])
    self.assertFalse((Path(temp)/'nodes'/f'research_analyst_{i}_excerpt_selection.json').exists())
   self.assertEqual(len(calls),2)
   with self.assertRaisesRegex(RuntimeError,'Role call bound exceeded'):adapter.call('Research Analyst',{}, {})
   self.assertEqual(len(calls),2)
 def test_fitting_packet_is_sent_unchanged_without_selection(self):
  packet={'task':'Small request','context':{'business':[],'mda':[],'release':[]},'expected_output':{}}
  schema={'type':'object','properties':{'ok':{'type':'boolean'}},'required':['ok'],'additionalProperties':False}
  sent=[]
  def complete(**body):
   sent.append(json.loads(body['messages'][1]['content']))
   return SimpleNamespace(id='fixture',choices=[SimpleNamespace(finish_reason='stop',message=SimpleNamespace(content='{"ok":true}',refusal=None))],model_dump=lambda **kwargs:{'choices':[{'finish_reason':'stop','message':{'content':'{"ok":true}'}}]})
  client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=complete)))
  with tempfile.TemporaryDirectory() as temp,patch.object(socket.socket,'connect',side_effect=AssertionError('No network')):
   adapter=SingleCalls('placeholder',Path(temp),client=client)
   adapter.call('Research Analyst',packet,schema)
   self.assertEqual(sent,[packet]);self.assertFalse(list((Path(temp)/'nodes').glob('*excerpt*')))
 def test_adapter_checks_positional_then_excerpt_budget_in_order(self):
  d=self.requests()[0]
  original=d['packet']
  sent=[]
  def complete(**body):
   sent.append(json.loads(body['messages'][1]['content']))
   output={'parts':[], 'metric_ids':[]}
   return SimpleNamespace(id='fixture',choices=[SimpleNamespace(
    finish_reason='stop',message=SimpleNamespace(content=json.dumps(output),refusal=None))])
  client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=complete)))
  schema={'type':'object'}
  for limit,expects_excerpt in [(42000,False),(22000,True)]:
   def budget(body):
    measured=request_budget(body)
    return {**measured,'fits':measured['estimated_input_tokens']<=limit}
   with self.subTest(limit=limit),tempfile.TemporaryDirectory() as temp,patch('team_runtime.request_budget',side_effect=budget):
    adapter=SingleCalls('placeholder',Path(temp),client=client)
    adapter.call('Research Analyst',original,schema)
    nodes=Path(temp)/'nodes'
    self.assertFalse(json.loads((nodes/'research_analyst_1_table_named_budget.json').read_text())['fits'])
    self.assertEqual((nodes/'research_analyst_1_excerpt_selection.json').exists(),expects_excerpt)
    restored=unpack_source_tables(sent[-1])
    self.assertEqual(restored['context']['release'],original['context']['release'])
    self.assertEqual(restored['context']['skill'],original['context']['skill'])
    if expects_excerpt:
     self.assertLess(len(restored['context']['business']),len(original['context']['business']))
     self.assertIn('filing_excerpt_policy',restored['expected_output'])
    else:
     self.assertEqual(restored,original)
  self.assertEqual(len(sent),2)
 def test_adapter_keeps_guard_when_protected_content_exceeds_limit(self):
  client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kwargs:self.fail('Blocked request reached provider'))))
  with tempfile.TemporaryDirectory() as temp,patch('team_runtime.request_budget',return_value={'fits':False,'estimated_input_tokens':100000,'requested_output_tokens':8192,'safety_margin_tokens':2048,'context_window':65536}):
   adapter=SingleCalls('placeholder',Path(temp),client=client)
   d=self.requests()[0]
   with self.assertRaisesRegex(RuntimeError,'context_budget'):adapter.call('Research Analyst',d['packet'],d['schema'])
   self.assertTrue((Path(temp)/'nodes/research_analyst_1_excerpt_selection_failure.json').exists())
   self.assertFalse((Path(temp)/'nodes/research_analyst_1_response.json').exists())

"""Real CrewAI Flow + SDK boundary stubs; no SEC/model requests or .env reads."""
from copy import deepcopy
import contextlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from desk_flow import EquityTeamFlow, VerificationFlow, Runtime, copy_saved_run, main
from desk_verifier import report_numbers
from equity_desk import save_json
from research_roles import RESEARCH, FINANCIAL, ADVISOR, MANAGER, PARTS
from team_runtime import SingleCalls, unique_folder
from test_research_roles import FixtureDesk,quarter_claims


class ToolDesk(FixtureDesk):
    def step1(self): save_json(self.folder()/'company.json',self.company())
    def step2(self): save_json(self.folder()/'selected_filings.json',self.selections())
    def step3(self): print('Saved fixture filing texts.')
    def step4(self): save_json(self.folder()/'facts.json',self.facts())
    def step5(self): print('Fixture Python ratios are already saved.')
    def step6(self): print('Fixture quarter source lines are already saved.')
    def step7(self): print('Fixture peers are already saved.')


class Response:
    def __init__(self,value):
        self.id='fixture-response'
        self.model='gpt-oss:120b'
        self.choices=[SimpleNamespace(finish_reason='stop',message=SimpleNamespace(
            content=json.dumps(value),tool_calls=None,refusal=None))]


class Provider:
    def __init__(self,repair=False,broken_role=None):
        self.requests=[]
        self.repair=repair
        self.broken_role=broken_role
        self.manager_calls=0
        self.chat=SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self,**kwargs):
        self.requests.append(deepcopy(kwargs))
        instructions=kwargs['messages'][0]['content']
        packet=json.loads(kwargs['messages'][1]['content'])
        if 'You are the Verifier' in instructions:
            return Response({'checks':[{'id':key,'status':'correct','reason':'Meaning and definition match.',
                'replacement':None,'ratio_replacement':None} for key in packet['expected_output']['number_ids']]})
        role=next(role for role in (RESEARCH,FINANCIAL,ADVISOR,MANAGER) if 'You are the '+role+'.' in instructions)
        if role==self.broken_role: raise RuntimeError('fixture outage')
        if role==MANAGER:
            self.manager_calls+=1
            return Response({'checks':[{'part':title,'passed':not(self.repair and self.manager_calls==1 and title==PARTS[1]),
                'issues':['Retain the execution-risk condition.'] if self.repair and self.manager_calls==1 and title==PARTS[1] else []} for title in PARTS]})
        if role==RESEARCH:
            self.assert_context(packet,{'business','mda','release'})
            source=next(s for s in packet['context']['business'] if 'subscription' in s['quote'])
            return Response({'parts':[{'title':title,'claims':[{'text':('Insight: Recurring subscriptions support revenue visibility, subject to renewals.' if title == PARTS[0] else 'The business uses a subscription model.'),
                'evidence':[{'source_id':source['source_id'],'quote':source['quote']}],'calculation_ids':[]}]}
                for title in packet['expected_output']['parts']],'metric_ids':[]})
        if role==FINANCIAL:
            self.assert_context(packet,{'facts','ratios','quarter','peers','definitions','price'})
            source=next(s for s in packet['context']['ratios'] if s['source_id']=='ratio:subject:operating_margin_pct')
            return Response({'parts':[{'title':PARTS[2],'claims':[{'text':'Insight: The cited operating margin supports profitability if the cost mix holds.',
                'evidence':[{'source_id':source['source_id'],'quote':source['quote']}],
                'calculation_ids':[source['source_id']]},*quarter_claims(packet)]}],'metric_ids':packet['expected_output']['required_metric_ids']})
        self.assert_context(packet,{'research_analyst','financial_analyst'})
        return Response({'thesis':'The cited business model and profitability support the thesis, subject to execution risk.',
            'recommendation':'Hold','deciding_metric_id':'ratio:subject:operating_margin_pct',
            'rationale':'Insight: Reassess the recommendation if the operating margin falls as costs rise.'})

    @staticmethod
    def assert_context(packet,expected):
        if set(packet)!= {'task','context','expected_output'} or set(packet['context'])!=expected:
            raise AssertionError('Unexpected state leaked into role context.')


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.folder=Path(self.temp.name)
    def tearDown(self): self.temp.cleanup()

    def run_flow(self,provider=None):
        provider=provider or Provider()
        def factory(args):
            desk=ToolDesk(self.folder); desk.args=args
            return desk
        runtime=Runtime('fixture-key',None,calls_factory=lambda folder:SingleCalls('fixture-key',folder,client=provider),desk_factory=factory)
        flow=EquityTeamFlow(runtime)
        with contextlib.redirect_stdout(io.StringIO()):
            result=flow.kickoff(inputs={'ticker':'TEST','peers':['PEER'],'price':60})
        return flow,provider,result

    def test_real_flow_has_fixed_order_no_router_and_mandatory_verifier(self):
        flow,provider,result=self.run_flow()
        self.assertEqual(flow.state.node_order,['Steps',RESEARCH,FINANCIAL,ADVISOR,MANAGER,'Verifier'])
        self.assertTrue(Path(result).is_file())
        self.assertIsNone(flow.memory)
        batches=flow.state.outputs['Verifier']['batch_count']
        self.assertEqual(flow.state.call_counts,{RESEARCH:1,FINANCIAL:1,ADVISOR:1,MANAGER:1,'Verifier':batches})
        self.assertEqual(len(provider.requests),4+batches)
        for request in provider.requests:
            self.assertNotIn('tools',request)
            self.assertNotIn('previous_response_id',request)
            self.assertNotIn('store',request)
            self.assertFalse(request['stream'])
            self.assertEqual(len(request['messages']),2)
            self.assertEqual(request['messages'][0]['role'],'system')
        self.assertEqual(set(flow._definition.methods),{'steps','research_analyst','financial_analyst','investment_advisor','strategy_manager','verifier'})

    def test_missing_manager_review_cannot_be_a_pass(self):
        flow, _, _ = self.run_flow()
        result = flow.state.outputs['Verifier']
        (self.folder / 'review_final.json').unlink()
        with (patch('desk_flow.Verifier.run', return_value=result),
              patch('desk_flow.audit'), contextlib.redirect_stdout(io.StringIO())):
            flow._runtime.verifier(flow.state)
        self.assertEqual(flow.state.outputs['Run Status']['status'], 'needs_review')

    def test_verified_advisor_rating_reaches_joined_final_report(self):
        from integrated_desk.pipeline import Desk

        flow, _, _ = self.run_flow()
        self.assertEqual(flow.state.outputs['Run Status']['status'], 'passed')
        save_json(self.folder / 'company.json', {'ticker': 'TEST', 'cik': '0000000001'})
        with tempfile.TemporaryDirectory() as output, contextlib.redirect_stdout(io.StringIO()):
            desk = Desk(output)
            joined = desk.execute('TEST', team_run=self.folder)
            final = (joined / 'final_report.md').read_text()
            status = json.loads((joined / 'status.json').read_text())
            self.assertEqual(status['status'], 'completed')
            self.assertIn('**Hold**', final)
            self.assertIn('Deciding number:', final)
            self.assertIn('## Worksheet', final)
            self.assertEqual(status['client_view'], 'withheld')
            replay = Desk(Path(output) / 'replay').replay(joined)
            self.assertEqual((replay / 'final_report.md').read_bytes(), (joined / 'final_report.md').read_bytes())

    def test_corrected_mark_does_not_approve_advisor_for_release(self):
        flow, _, _ = self.run_flow()
        self.assertEqual(flow.state.outputs['Run Status']['advisor']['release_status'],
                         'approved_for_research_report')
        result = deepcopy(flow.state.outputs['Verifier'])
        result['marks'][0].update(mark='wrong', correction='100')
        # A correction can leave zero unresolved numbers, but the original
        # draft still has a non-correct mark and cannot pass the Desk hook.
        self.assertEqual(result['unresolved_count'], 0)
        with (patch('desk_flow.Verifier.run', return_value=result),
              patch('desk_flow.audit'), contextlib.redirect_stdout(io.StringIO())):
            flow._runtime.verifier(flow.state)
        status = flow.state.outputs['Run Status']
        self.assertEqual(status['status'], 'needs_review')
        self.assertTrue(status['advisor']['generated'])
        self.assertEqual(status['advisor']['release_status'], 'provisional')
        self.assertFalse(status['advisor']['verifier_clear'])

    def test_saved_inputs_outputs_report_header_and_every_tool(self):
        flow,_,_=self.run_flow()
        nodes=self.folder/'nodes'
        for stage in ['steps','research_analyst_1','financial_analyst_1','investment_advisor_1','strategy_manager_1','verifier_1']:
            self.assertTrue((nodes/(stage+'_input.json')).exists(),stage)
            self.assertTrue((nodes/(stage+'_output.json')).exists(),stage)
        for step in range(1,8):
            self.assertTrue((nodes/f'step_{step}_input.json').exists())
            self.assertTrue((nodes/f'step_{step}_output.json').exists())
        report=(self.folder/'report.md').read_text()
        verified=(self.folder/'verified_report.md').read_text()
        self.assertEqual(report.splitlines()[0],verified.splitlines()[0])
        self.assertTrue(verified.splitlines()[2].startswith('| ID |'))
        for title in PARTS: self.assertEqual(report.count('## '+title+'\n'),1)
        for path in nodes.glob('*.json'): self.assertNotIn('fixture-key',path.read_text())
        self.assertTrue(all(row['mark']=='correct' for row in flow.state.outputs['Verifier']['marks']))
        self.assertTrue((self.folder/'facts.json').exists())

    def test_repair_schedule_bounds_calls_and_refreshes_advisor_once(self):
        flow,provider,_=self.run_flow(Provider(repair=True))
        self.assertEqual(flow.state.node_order,['Steps',RESEARCH,FINANCIAL,ADVISOR,MANAGER,'Verifier'])
        self.assertEqual(flow.state.call_counts[RESEARCH],2)
        self.assertEqual(flow.state.call_counts[ADVISOR],2)
        self.assertEqual(flow.state.call_counts[MANAGER],2)
        self.assertEqual(flow.state.call_counts[FINANCIAL],1)
        self.assertEqual(flow.state.call_counts['Verifier'],flow.state.outputs['Verifier']['batch_count'])
        self.assertLessEqual(max(n for role,n in flow.state.call_counts.items() if role!='Verifier'),2)
        request=json.loads((self.folder/'nodes/research_analyst_2_input.json').read_text())
        self.assertEqual(request['packet']['expected_output']['parts'],[PARTS[1]])

    def test_verifier_still_runs_after_failed_role_and_failed_manager(self):
        flow,_,_=self.run_flow(Provider(broken_role=MANAGER))
        self.assertEqual(flow.state.node_order[-1],'Verifier')
        self.assertTrue((self.folder/'verified_report.md').exists())
        self.assertEqual(flow.state.call_counts[MANAGER],2)
        self.assertEqual(flow.state.call_counts['Verifier'],flow.state.outputs['Verifier']['batch_count'])
        report = (self.folder / 'report.md').read_text()
        self.assertIn('Provisional advisor assessment', report)
        self.assertIn('**Hold**', report)

    def test_unmatched_citation_is_withheld_from_report_and_preserved_in_audit(self):
        class BadCitationProvider(Provider):
            def create(self, **kwargs):
                response = super().create(**kwargs)
                if 'You are the Research Analyst.' not in kwargs['messages'][0]['content']:
                    return response
                payload = json.loads(response.choices[0].message.content)
                for part in payload['parts']:
                    if part['title'] == PARTS[0]:
                        claim = part['claims'][0]
                        claim['text'] = 'Insight: An unsupported driver explains the result.'
                        claim['evidence'][0]['quote'] = 'This quotation is absent from the filing.'
                return Response(payload)

        flow, _, _ = self.run_flow(BadCitationProvider())
        for name in ('report.md', 'verified_report.md'):
            report = (self.folder / name).read_text()
            self.assertIn('Claim withheld', report)
            self.assertNotIn('An unsupported driver', report)
            self.assertNotIn('This quotation is absent', report)
        self.assertIn('An unsupported driver', (self.folder / 'research_analyst.json').read_text())
        self.assertNotEqual(flow.state.outputs['Run Status']['status'], 'passed')
        self.assertEqual(flow.state.node_order[-1], 'Verifier')

    def test_verify_only_copies_sources_and_never_changes_original(self):
        self.run_flow()
        original={p.relative_to(self.folder).as_posix():p.read_bytes() for p in self.folder.rglob('*') if p.is_file()}
        with tempfile.TemporaryDirectory() as destination_parent:
            copied=copy_saved_run(self.folder,Path(destination_parent))
            provider=Provider(); calls=SingleCalls('fixture-key',copied,client=provider)
            with contextlib.redirect_stdout(io.StringIO()):
                VerificationFlow(calls).kickoff(inputs={'folder':str(copied)})
            batches=json.loads((copied/'verifier_output.json').read_text())['batches']
            self.assertEqual(calls.counts,{})
            self.assertEqual(len(provider.requests),0)
            self.assertTrue(all(row['cached_from'] for row in batches))
            self.assertFalse((copied/'research_analyst.json').exists())
            self.assertTrue((copied/'facts.json').exists())
            self.assertTrue((copied/'verified_report.md').exists())
            self.assertNotEqual(copied,self.folder)
        self.assertEqual(original,{p.relative_to(self.folder).as_posix():p.read_bytes() for p in self.folder.rglob('*') if p.is_file()})

    def test_unique_folders_never_reuse_an_earlier_directory(self):
        a,_=unique_folder('Fixture issuer',self.folder)
        b,_=unique_folder('Fixture issuer',self.folder)
        self.assertNotEqual(a,b)
        self.assertTrue(a.is_dir() and b.is_dir())

    def test_call_limit_is_checked_before_sdk_request(self):
        provider=Provider(); calls=SingleCalls('fixture-key',self.folder,client=provider)
        # Bound applies even when caller attempts to bypass graph services.
        calls.counts[RESEARCH]=2
        with self.assertRaises(RuntimeError): calls.call(RESEARCH,{}, {})
        self.assertFalse(provider.requests)

    def test_cli_has_no_skip_verifier_option(self):
        for flag in ('--data-only','--step','--no-verify','--skip-verifier'):
            with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
                main(['TEST',flag])

    def test_verify_only_cli_does_not_require_sec_user_agent_or_call_sec(self):
        self.run_flow()
        with tempfile.TemporaryDirectory() as destination_parent:
            original_copy=copy_saved_run
            provider=Provider()
            with patch('desk_flow.dotenv_values',return_value={'API_KEY':'fixture-key'}), \
                 patch('desk_flow.SecClient',side_effect=AssertionError('SEC must not run')), \
                 patch('desk_flow.copy_saved_run',side_effect=lambda path:original_copy(path,Path(destination_parent))), \
                 patch('desk_flow.SingleCalls',side_effect=lambda key,folder:SingleCalls(key,folder,client=provider)), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(['--verify-only',str(self.folder)]),0)
            self.assertEqual(len(provider.requests),0)  # Exact completed batches reused.

    def test_integrated_desk_can_recheck_saved_draft_without_sec_or_analysts(self):
        import shutil
        from desk import main as desk_main

        self.run_flow()
        original=(self.folder/'report.md').read_bytes()
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            saved_run=root/'saved'
            shutil.copytree(self.folder,saved_run/'team')
            output=root/'verification'
            provider=Provider()
            with patch('dotenv.dotenv_values',return_value={'API_KEY':'fixture-key'}), \
                 patch('requests.get',side_effect=AssertionError('SEC must not run')), \
                 patch('desk_flow.Runtime',side_effect=AssertionError('Analysts must not run')), \
                 patch('team_runtime.SingleCalls',side_effect=lambda key,folder,**_:SingleCalls(key,folder,client=provider)), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(desk_main(['--verify-only',str(saved_run),'--output',str(output),
                                            '--provider','purdue']),0)
            reviewed,=output.iterdir()
            self.assertTrue(provider.requests)
            self.assertTrue((reviewed/'verified_report.md').is_file())
            self.assertEqual((saved_run/'team/report.md').read_bytes(),original)


if __name__=='__main__': unittest.main()

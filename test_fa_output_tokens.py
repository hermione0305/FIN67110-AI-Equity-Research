"""Offline role allowance, context guard and strict completion regressions."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from purdue_api import request_parameters,request_budget,settings
from research_roles import FINANCIAL,RESEARCH,ADVISOR,MANAGER
from team_runtime import SingleCalls

SCHEMA={'type':'object','properties':{'ok':{'type':'boolean'}},'required':['ok'],'additionalProperties':False}
PACKET={'task':'Initial financial analysis','context':{},'expected_output':{'ok':'boolean'}}


def response(reason='stop',content='{"ok":true}'):
    return SimpleNamespace(id='offline-response',choices=[SimpleNamespace(finish_reason=reason,
        message=SimpleNamespace(content=content,tool_calls=None,refusal=None))])


class FinancialAllowanceTests(unittest.TestCase):
    role = FINANCIAL

    def test_only_financial_analyst_and_manager_have_larger_allowance(self):
        self.assertEqual(settings().max_tokens,8192)
        for role in (RESEARCH,ADVISOR,MANAGER,'Verifier',None,FINANCIAL):
            with self.subTest(role=role):
                body=request_parameters('gpt-oss:120b','instructions',PACKET,SCHEMA,role=role)
                self.assertEqual(body['max_tokens'],16384 if role in (FINANCIAL,MANAGER) else 8192)
                self.assertEqual(request_budget(body)['requested_output_tokens'],body['max_tokens'])

    def test_initial_and_repair_send_and_budget_16384_then_block_third_visit(self):
        observed=[]
        def create(**kwargs):observed.append(kwargs);return response()
        client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        with tempfile.TemporaryDirectory() as folder:
            calls=SingleCalls('offline-key',Path(folder),client=client)
            for visit in (1,2):
                packet={**PACKET,'task':'Initial analysis' if visit==1 else 'One repair pass'}
                self.assertEqual(calls.call(self.role,packet,SCHEMA),{'ok':True})
                basename=self.role.lower().replace(' ','_')
                budget=json.loads((Path(folder)/f'nodes/{basename}_{visit}_budget.json').read_text())
                self.assertEqual(budget['requested_output_tokens'],16384)
                self.assertTrue(budget['fits'])
                self.assertEqual(budget['context_window'],65536)
                self.assertEqual(budget['safety_margin_tokens'],2048)
            with self.assertRaisesRegex(RuntimeError,'Role call bound exceeded'):
                calls.call(self.role,PACKET,SCHEMA)
            self.assertEqual(calls.counts[self.role],2)
        self.assertEqual(len(observed),2)
        self.assertEqual([body['max_tokens'] for body in observed],[16384,16384])

    def test_bigger_output_reservation_blocks_both_visits_before_request(self):
        # This input fits with 8,192 output tokens, but not with 16,384.
        packet={**PACKET,'context':{'text':'item '*50000}}
        old=request_budget(request_parameters('gpt-oss:120b','instructions',packet,SCHEMA,role=RESEARCH))
        new=request_budget(request_parameters('gpt-oss:120b','instructions',packet,SCHEMA,role=self.role))
        self.assertTrue(old['fits']);self.assertFalse(new['fits'])
        self.assertEqual(old['estimated_input_tokens'],new['estimated_input_tokens'])
        attempts=[]
        def create(**kwargs):attempts.append(kwargs);raise AssertionError('Over-budget request must not be sent.')
        client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        with tempfile.TemporaryDirectory() as folder:
            calls=SingleCalls('offline-key',Path(folder),client=client)
            for visit in (1,2):
                with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(RuntimeError):
                    calls.call(self.role,packet,SCHEMA)
                basename=self.role.lower().replace(' ','_')
                budget=json.loads((Path(folder)/f'nodes/{basename}_{visit}_budget.json').read_text())
                output=json.loads((Path(folder)/f'nodes/{basename}_{visit}_output.json').read_text())
                self.assertEqual(budget['requested_output_tokens'],16384)
                self.assertFalse(budget['fits'])
                self.assertGreater(budget['estimated_input_tokens']+16384+budget['safety_margin_tokens'],65536)
                self.assertEqual(output['diagnostic']['stage'],'context_budget')
        self.assertEqual(attempts,[])

    def test_length_is_rejected_even_if_json_is_parseable_without_retry(self):
        attempts=[]
        texts=['{"ok":true}','{"ok":']
        def create(**kwargs):
            attempts.append(kwargs)
            return response('length',texts[len(attempts)-1])
        client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        with tempfile.TemporaryDirectory() as folder:
            calls=SingleCalls('offline-key',Path(folder),client=client)
            for visit in (1,2):
                with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(RuntimeError):
                    calls.call(self.role,PACKET,SCHEMA)
                basename=self.role.lower().replace(' ','_')
                output=json.loads((Path(folder)/f'nodes/{basename}_{visit}_output.json').read_text())
                self.assertEqual(output['diagnostic']['stage'],'response_status')
                self.assertEqual(output['diagnostic']['finish_reason'],'length')
                self.assertNotIn('output',output)
                self.assertEqual(len(attempts),visit) # Exactly one request per visit; no retry.
            with self.assertRaisesRegex(RuntimeError,'Role call bound exceeded'):
                calls.call(self.role,PACKET,SCHEMA)
        self.assertEqual(len(attempts),2)
        self.assertTrue(all(body['max_tokens']==16384 for body in attempts))


class ManagerAllowanceTests(FinancialAllowanceTests):
    """Both Manager visits reserve output, enforce context and reject length."""
    role = MANAGER

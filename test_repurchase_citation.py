"""Offline regression for saved line 505's paired repurchase values."""
from copy import deepcopy
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from period_binding import PeriodResolver
from quote_matching import direct_quote_matches
from research_roles import check_claim,RESEARCH
from team_runtime import ReportCompiler
from desk_verifier import SavedEvidence,report_numbers
from test_period_binding import CALENDAR

HEADING='Item 7—Management’s Discussion and Analysis (amounts in millions, except per share, share, percentages and warehouse count data)'
SENTENCE=('During 2026 and 2025, we repurchased 891,000 and 943,000 shares of common stock, '
          'at an average price per share of $950.90 and $957.66, totaling $847 and $903.')
ALTERED='During 2026 ... we repurchased 891,000 ... shares ... at an average price per share of $950.90 ..., totaling $847 ...'


class RepurchaseCitationTests(unittest.TestCase):
    def test_literal_quote_and_required_full_paired_sentence(self):
        self.assertFalse(direct_quote_matches(ALTERED,SENTENCE))
        self.assertFalse(direct_quote_matches('$847',SENTENCE))
        self.assertFalse(direct_quote_matches(SENTENCE.replace(' and 2025',''),SENTENCE))
        self.assertTrue(direct_quote_matches(SENTENCE,SENTENCE))
        source={'source_id':'10-K:L505','kind':'line','quote':SENTENCE}
        claim={'text':'Repurchases continued.','evidence':[{'source_id':source['source_id'],'quote':ALTERED}],'calculation_ids':[]}
        self.assertTrue(check_claim(claim,{source['source_id']:source},{source['source_id']},RESEARCH))
        claim['evidence'][0]['quote']=SENTENCE
        self.assertEqual(check_claim(claim,{source['source_id']:source},{source['source_id']},RESEARCH),[])

    def test_all_six_values_period_units_and_verifier_guards(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder);text='\n'.join([CALENDAR,HEADING,SENTENCE])
            (path/'10-K.txt').write_text(text)
            record={'source_id':'10-K:L3','kind':'line','document':'10-K','line':3,
                    'quote':SENTENCE,'filing':'test-accession','period_end':'2026-08-30'}
            bundle=SimpleNamespace(desk=SimpleNamespace(folder=lambda:path),sources={})
            compiler=ReportCompiler(SimpleNamespace(bundle=bundle))
            entries=report_numbers(compiler.prose(SENTENCE,[record],source_quote=True))
            evidence=SavedEvidence(path)
            for value,fy,unit in [('891000','2026-08-30','shares'),('943000','2025-08-31','shares'),
                                  ('950.9','2026-08-30','USD/share'),('957.66','2025-08-31','USD/share'),
                                  ('847','2026-08-30','USD millions'),('903','2025-08-31','USD millions')]:
                entry=next(e for e in entries if e['value']==value)
                self.assertEqual(entry['source']['period_end'],fy)
                self.assertEqual(entry['source']['unit'],unit)
                self.assertEqual(evidence.code_check(entry)[0],'correct')
                bad=deepcopy(entry);bad['source']['period_end']='2024-09-01'
                self.assertEqual(evidence.code_check(bad)[0],'wrong')
            total=next(e for e in entries if e['value']=='847')
            self.assertIn(2,[e['line'] for e in total['source']['period_evidence']])
            bad=deepcopy(total);bad['source']['quote']='$847'
            self.assertEqual(evidence.code_check(bad)[0],'unsupported')
            bad=deepcopy(total);bad['source']['unit']='USD'
            self.assertEqual(evidence.code_check(bad)[0],'wrong')

    def test_missing_calendar_or_unit_stays_unresolved(self):
        for text in ['\n'.join([HEADING,SENTENCE]),'\n'.join([CALENDAR,SENTENCE])]:
            resolver=PeriodResolver({'10-K':text})
            result=resolver.bind('10-K',len(text.splitlines()),847)
            self.assertEqual(result['status'],'unresolved')
        # Different Item scope must not inherit an earlier section's unit.
        text='\n'.join([CALENDAR,HEADING,'Item 8—Financial Statements',SENTENCE])
        self.assertEqual(PeriodResolver({'10-K':text}).bind('10-K',4,847)['status'],'unresolved')

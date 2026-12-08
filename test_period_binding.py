"""Offline period-binding regressions, including the saved N00075 table pattern."""
from copy import deepcopy
import contextlib
import io
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from period_binding import PeriodResolver,TOKEN
from team_runtime import ReportCompiler
from desk_verifier import PERIOD_LABELS,SavedEvidence,report_numbers,Verifier
from test_desk_verifier import Replies

CALENDAR=('References to 2026, 2025, and 2024 relate to the 52-week fiscal years '
          'ended August 30, 2026, August 31, 2025, and September 1, 2024.')
ROW='SG&A expenses as a percentage of net sales | 9.15 | % | | 9.25 | % | | 9.14 | %'


class PeriodBindingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.folder=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()

    def compile(self,lines,quote=None,prose=None,row=None):
        self.lines=lines
        (self.folder/'10-K.txt').write_text('\n'.join(lines)+'\n')
        row = len(lines) if row is None else row
        self.record={'source_id':f'10-K:L{row}','kind':'line','document':'10-K','line':row,
                     'quote':lines[row-1],'filing':'0000000001-26-000001','period_end':'2026-08-30'}
        desk=SimpleNamespace(folder=lambda:self.folder)
        bundle=SimpleNamespace(desk=desk,sources={},required_quarter_metrics=[])
        compiler=ReportCompiler(SimpleNamespace(bundle=bundle))
        rendered=compiler.prose(prose or quote or lines[row-1],[self.record],source_quote=prose is None)
        return rendered,report_numbers(rendered)

    def test_n00075_reproduction_current_prior_and_older_columns(self):
        rendered,entries=self.compile([CALENDAR,'| 2026 | | 2025 | | 2024',ROW])
        self.assertEqual(self.record['period_end'],'2026-08-30') # Former shared filing period.
        self.assertEqual([e['source']['period_end'] for e in entries],['2026-08-30','2025-08-31','2024-09-01'])
        self.assertEqual([e['source']['column'] for e in entries],[0,1,2])
        evidence=SavedEvidence(self.folder)
        self.assertTrue(all(evidence.code_check(e)[0]=='correct' for e in entries))
        self.assertEqual(entries[1]['value'],'9.25')
        self.assertEqual([s['line'] for s in entries[1]['source']['period_evidence']],[1,2])

    def test_period_labels_are_context_for_ordered_fiscal_comparisons(self):
        quote=('Net contracts decreased 2% in fiscal 2025 compared to fiscal 2024, '
               'from $10.07 billion (10,231 homes) to $9.85 billion (9,943 homes).')
        rendered,_=self.compile([CALENDAR,quote])
        verified=report_numbers(rendered+'\n'+PERIOD_LABELS)
        self.assertEqual([row['value'] for row in verified],['2','10.07','10231','9.85','9943'])
        older,newer=verified[2],verified[4]
        self.assertEqual((older['source']['period_end'],newer['source']['period_end']),
                         ('2024-09-01','2025-08-31'))
        evidence=SavedEvidence(self.folder,bind_fiscal_changes=True)
        self.assertEqual(evidence.code_check(older)[0],'correct')
        self.assertEqual(evidence.code_check(newer)[0],'correct')
        wrong=deepcopy(older)
        wrong['source']['period_end']='2025-08-31'
        self.assertEqual(evidence.code_check(wrong)[0],'wrong')
        dates='At October 31, 2025, there were 24 states. On Oct 31 2024, there were 23 states. Sales total $2,025.'
        self.assertEqual([row['value'] for row in report_numbers(dates+'\n'+PERIOD_LABELS)],['24','23','2025'])

    def test_tol_quarter_highlights_bind_each_comparison_to_dated_table(self):
        lines=['FY 2026\'s Fourth Quarter Financial Highlights (Compared to FY 2025\'s Fourth Quarter):',
               '• Net income and earnings per diluted share were $381.4 million and $4.11, respectively, compared to net income of $446.7 million and $4.58 per diluted share in FY 2025\'s fourth quarter.',
               '• Home sales revenues were $3.55 billion compared to $3.41 billion in FY 2025\'s fourth quarter; delivered homes were 3,432 compared to 3,443 in FY 2025\'s fourth quarter.',
               '| Three Months Ended October 31, | | Year Ended October 31,',
               '| 2026 | | 2025 | | 2026 | | 2025']
        release='\n'.join(['']*10+lines+['']*5)
        resolver=PeriodResolver({'earnings_release_99_1':release})
        for line,value,expected,unit in ((12,'4.11','2026-10-31','USD/share'),
                                          (12,'4.58','2025-10-31','USD/share'),
                                          (13,'3.55','2026-10-31','USD billion'),
                                          (13,'3.41','2025-10-31','USD billion'),
                                          (13,'3432','2026-10-31','homes'),
                                          (13,'3443','2025-10-31','homes')):
            source_line=lines[line-11]
            token=next(m for m in TOKEN.finditer(source_line)
                       if m.group().replace('$','').replace(',','')==value)
            binding=resolver.bind('earnings_release_99_1',line,token.group(),span=list(token.span()))
            self.assertEqual(binding['status'],'resolved')
            self.assertEqual(binding['period_end'],expected)
            self.assertEqual(binding['unit'],unit)

    def test_tol_quarter_repurchases_inherit_only_the_explicit_q4_section(self):
        lines=['FY 2026\'s Fourth Quarter Financial Highlights (Compared to FY 2025\'s Fourth Quarter):',
               '• The Company repurchased approximately 2.0 million shares at an average price of $138.95 per share for a total purchase price of $276.2 million.',
               'Full FY 2026 Financial Highlights (Compared to Full FY 2025):',
               '◦ The Company repurchased approximately 4.9 million shares at an average price of $143.39 per share for a total purchase price of $708.8 million.',
               '| Three Months Ended October 31, | | Year Ended October 31,',
               '| 2026 | | 2025 | | 2026 | | 2025']
        release='\n'.join(['']*10+lines)
        resolver=PeriodResolver({'earnings_release_99_1':release})
        quarter=lines[1]; annual=lines[3]
        for source_line,value,unit in ((12,'2.0','million shares'),(12,'138.95','USD/share'),
                                        (12,'276.2','USD million')):
            token=next(m for m in TOKEN.finditer(quarter) if m.group().replace('$','')==value)
            binding=resolver.bind('earnings_release_99_1',source_line,token.group(),span=list(token.span()))
            self.assertEqual((binding['status'],binding['period_end'],binding['unit']),
                             ('resolved','2026-10-31',unit))
        token=next(m for m in TOKEN.finditer(annual) if m.group().replace('$','')=='708.8')
        self.assertEqual(resolver.bind('earnings_release_99_1',14,token.group(),span=list(token.span()))['status'],'unresolved')

    def test_fiscal_years_before_respectively_percentages_keep_value_order(self):
        claim=('In fiscal 2025 and 2024, approximately 54% and 49% of deliveries '
               'were spec homes, respectively.')
        resolver=PeriodResolver({'10-K':CALENDAR+'\n'+claim},bind_fiscal_changes=True)
        rows=[]
        for token in TOKEN.finditer(claim):
            if token.group().endswith('%'):
                rows.append(resolver.bind('10-K',2,token.group(),span=list(token.span())))
        self.assertEqual([row['period_end'] for row in rows],['2025-08-31','2024-09-01'])
        self.assertTrue(all(row['status']=='resolved' for row in rows))

    def test_contact_phone_is_not_a_financial_claim(self):
        self.assertEqual(report_numbers('FOR IMMEDIATE RELEASE | CONTACT: Person (215) 478-3820'),[])

    def test_draft_check_flags_wrong_year_before_the_repair_pass(self):
        quote=('Net contracts decreased 2% in fiscal 2025 compared to fiscal 2024, '
               'from $10.07 billion (10,231 homes) to $9.85 billion (9,943 homes).')
        self.compile([CALENDAR,quote])
        key = self.record['source_id']
        bundle = SimpleNamespace(desk=SimpleNamespace(folder=lambda:self.folder),sources={key:self.record})
        compiler = ReportCompiler(SimpleNamespace(bundle=bundle))
        evidence = SavedEvidence(self.folder,bind_fiscal_changes=True)
        claim = {'text':'The company signed contracts for 9,943 homes in fiscal 2024.',
                 'evidence':[{'source_id':key,'quote':quote}]}
        self.assertTrue(any('9,943:' in message and 'Explicit claim period disagrees' in message
                            for message in compiler.draft_number_issues(claim,evidence)))
        claim['text'] = claim['text'].replace('2024','2025')
        self.assertFalse(compiler.draft_number_issues(claim,evidence))

    def test_same_number_in_two_year_columns_uses_original_offsets(self):
        _,entries=self.compile([CALENDAR,'| 2026 | 2025','Revenue | 100 | 100'])
        self.assertEqual([e['source']['period_end'] for e in entries],['2026-08-30','2025-08-31'])
        self.assertNotEqual(entries[0]['source']['number_span'],entries[1]['source']['number_span'])
        _,ambiguous=self.compile([CALENDAR,'| 2026 | 2025','Revenue | 100 | 100'],quote='100')
        self.assertEqual(SavedEvidence(self.folder).code_check(ambiguous[0])[0],'unsupported')

    def test_quarterly_and_annual_values_on_same_line_keep_distinct_durations(self):
        lines=['| 16 Weeks Ended | 52 Weeks Ended',
               '| August 30, 2026 | August 31, 2025 | August 30, 2026 | August 31, 2025',
               'Revenue | 95,723 | 86,156 | 303,154 | 275,235']
        _,entries=self.compile(lines)
        self.assertEqual([e['source']['duration'] for e in entries],['16 weeks','16 weeks','52 weeks','52 weeks'])
        self.assertEqual([e['source']['period_start'] for e in entries],['2026-05-11','2025-05-12','2025-09-01','2024-09-02'])
        self.assertTrue(all(SavedEvidence(self.folder).code_check(e)[0]=='correct' for e in entries))

    def test_split_sales_table_keeps_quarter_and_ytd_amounts_separate(self):
        header = [
            '($ in millions)', '\u200b | \u200b',
            '| Second Quarter Ended | Two Quarters Ended |',
            '| August 15, | Percentage | August 16, | Percentage | '
            'August 15, | Percentage | August 16, | Percentage |',
            '| 2026 | Change (1) | 2025 | Change (2) | 2026 | Change (3) | 2025 | Change (4) |',
        ]
        sales = 'Total sales | $ | 34,621 | 2.0 | % | $ | 33,940 | 0.1 | % | $ | 80,742 | 2.1 | % | $ | 79,058 | 0.2 | %'
        _, entries = self.compile([*header, sales])
        amounts = entries[::2]
        self.assertEqual([e['source']['period_end'] for e in amounts],
                         ['2026-08-15', '2025-08-16', '2026-08-15', '2025-08-16'])
        self.assertEqual([e['source']['duration'] for e in amounts],
                         ['quarter', 'quarter', 'year to date', 'year to date'])
        evidence = SavedEvidence(self.folder)
        self.assertTrue(all(evidence.code_check(e)[0] == 'correct' for e in amounts))
        self.assertTrue(all(evidence.code_check(e)[0] == 'unsupported' for e in entries[1::2]))

        notes = [
            '(1) | This column represents the percentage change in the second quarter of 2026, compared to the second quarter of 2025.',
            '(2) | This column represents the percentage change in the second quarter of 2025, compared to the second quarter of 2024.',
            '(3) | This column represents the percentage change in the first two quarters of 2026, compared to the first two quarters of 2025.',
        ]
        _, with_notes = self.compile([*header, sales, *notes], row=len(header) + 1)
        evidence = SavedEvidence(self.folder)
        for position in (1, 5):
            entry = with_notes[position]
            self.assertEqual(entry['source']['comparison_period_end'], '2025-08-16')
            self.assertEqual(evidence.code_check(entry)[0], 'correct')
        for position in (3, 7):
            self.assertEqual(evidence.code_check(with_notes[position])[0], 'unsupported')
        notes[0] = notes[0].replace('2025.', '2024.')
        _, mismatched = self.compile([*header, sales, *notes], row=len(header) + 1)
        self.assertEqual(SavedEvidence(self.folder).code_check(mismatched[1])[0], 'unsupported')

        header[4] = header[4].replace('2026 | Change (3)', '2024 | Change (3)')
        _, conflicting = self.compile([*header, sales])
        self.assertTrue(all(SavedEvidence(self.folder).code_check(e)[0] == 'unsupported'
                            for e in conflicting))

    def test_equal_quarter_and_annual_values_still_use_their_own_columns(self):
        _,entries=self.compile(['| 16 Weeks Ended | 52 Weeks Ended',
            '| August 30, 2026 | August 31, 2025 | August 30, 2026 | August 31, 2025',
            'Revenue | 100 | 90 | 100 | 80'])
        self.assertEqual(entries[0]['source']['duration'],'16 weeks')
        self.assertEqual(entries[2]['source']['duration'],'52 weeks')

    def test_missing_calendar_and_conflicting_headers_remain_unsupported(self):
        cases=[['| 2026 | 2025','Revenue | 100 | 90'],
               ['| Current | Prior','Revenue | 100 | 90'],
               [CALENDAR,'| 2026 | 2025','| August 31, 2025 | August 30, 2026','Revenue | 100 | 90'],
               ['| August 32, 2026 | August 31, 2025','Revenue | 100 | 90'],
               ['| August 30, 2026 | August 30, 2026','Revenue | 100 | 90']]
        for lines in cases:
            with self.subTest(lines=lines):
                _,entries=self.compile(lines)
                self.assertTrue(all(e['source']['period_end'] is None for e in entries))
                self.assertTrue(all(SavedEvidence(self.folder).code_check(e)[0]=='unsupported' for e in entries))

    def test_conflicting_fiscal_calendar_does_not_choose_one(self):
        _,entries=self.compile([CALENDAR,CALENDAR.replace('August 31, 2025','September 1, 2025'),
                               '| 2026 | 2025','Revenue | 100 | 90'])
        self.assertEqual(entries[1]['source']['period_binding']['status'],'unresolved')
        self.assertEqual(SavedEvidence(self.folder).code_check(entries[1])[0],'unsupported')

    def test_relative_header_does_not_reuse_an_older_year_header(self):
        _,entries=self.compile([CALENDAR,'| 2026 | 2025','Old revenue | 120 | 110',
                               '| Current | Prior','New revenue | 100 | 90'])
        self.assertTrue(all(SavedEvidence(self.folder).code_check(e)[0]=='unsupported' for e in entries))

    def test_year_only_quarter_does_not_inherit_fiscal_year_end(self):
        _,entries=self.compile([CALENDAR,'| 16 Weeks Ended | 52 Weeks Ended',
                               '| 2026 | 2025 | 2026 | 2025','Revenue | 100 | 90 | 400 | 350'])
        self.assertTrue(all(e['source']['period_end'] is None for e in entries[:2]))
        self.assertEqual(entries[2]['source']['period_end'],'2026-08-30')
        self.assertEqual(entries[2]['source']['duration'],'52 weeks')

    def test_explicit_filing_text_binds_current_and_prior_clauses(self):
        _,entries=self.compile([CALENDAR,'Revenue was 120 during 2026 and 100 during 2025.'])
        values={e['value']:e['source']['period_end'] for e in entries}
        self.assertEqual(values['120'],'2026-08-30');self.assertEqual(values['100'],'2025-08-31')

    def test_explicit_dates_need_no_filing_current_period_fallback(self):
        _,entries=self.compile(['Balances were 500 at August 30, 2026 compared with 450 at August 31, 2025.'])
        values={e['value']:e['source']['period_end'] for e in entries}
        self.assertEqual(values['500'],'2026-08-30');self.assertEqual(values['450'],'2025-08-31')

    def test_table_with_change_columns_keeps_quarter_and_ytd_distinct(self):
        _,entries=self.compile([
            'The table reports revenue (dollars in millions):',
            '| Three Months Ended | Nine Months Ended',
            '| June 27, 2026 | June 28, 2025 | Change | June 27, 2026 | June 28, 2025 | Change',
            'Revenue | $ | 45,781 | $ | 41,198 | 11% | $ | 149,403 | $ | 134,161 | 11%'])
        sources=[e['source'] for e in entries]
        self.assertEqual([row['duration'] for row in sources],['3 months']*3+['9 months']*3)
        self.assertEqual([row['period_end'] for row in sources],['2026-06-27','2025-06-28','2026-06-27']*2)
        self.assertEqual([row['unit'] for row in sources],['USD millions','USD millions','percent']*2)
        self.assertEqual([row.get('comparison_period_end') for row in sources],
                         [None,None,'2025-06-28']*2)
        evidence=SavedEvidence(self.folder)
        self.assertTrue(all(evidence.code_check(entry)[0]=='correct' for entry in entries))
        for key,value in [('comparison_period_end','2024-06-28'),('duration','9 months'),('unit','USD millions')]:
            bad=deepcopy(entries[2]);bad['source'][key]=value
            self.assertEqual(evidence.code_check(bad)[0],'wrong')

    def test_parallel_values_follow_their_explicit_dates(self):
        _,entries=self.compile(['We operated 939, 914, and 890 warehouses at August 30, 2026, August 31, 2025, and September 1, 2024.'])
        values={e['value']:e['source']['period_end'] for e in entries}
        self.assertEqual([values[n] for n in ['939','914','890']],['2026-08-30','2025-08-31','2024-09-01'])

    def test_genuine_wrong_period_annotation_and_duration_still_fail(self):
        _,entries=self.compile([CALENDAR,'| 2026 | 2025 | 2024',ROW])
        bad=deepcopy(entries[1]);bad['source']['period_end']='2026-08-30'
        self.assertEqual(SavedEvidence(self.folder).code_check(bad)[0],'wrong')
        bad=deepcopy(entries[0]);bad['source']['duration']='16 weeks'
        self.assertEqual(SavedEvidence(self.folder).code_check(bad)[0],'wrong')

    def test_genuine_wrong_period_in_claim_is_not_silently_corrected(self):
        _,entries=self.compile([CALENDAR,'| 2026 | 2025 | 2024',ROW],prose='SG&A was 9.25% in fiscal 2026.')
        target=next(e for e in entries if e['value']=='9.25')
        self.assertEqual(target['source']['period_end'],'2025-08-31')
        self.assertEqual(SavedEvidence(self.folder).code_check(target)[0],'wrong')

    def test_wrong_annual_claim_about_quarter_value_with_same_end_date_fails(self):
        _,entries=self.compile(['| 16 Weeks Ended | 52 Weeks Ended',
            '| August 30, 2026 | August 31, 2025 | August 30, 2026 | August 31, 2025',
            'Revenue | 95,723 | 86,156 | 303,154 | 275,235'],
            prose='Revenue was 95,723 for the 52 weeks ended August 30, 2026.')
        target=next(e for e in entries if e['value']=='95723')
        self.assertEqual(target['source']['duration'],'16 weeks')
        self.assertEqual(SavedEvidence(self.folder).code_check(target)[0],'wrong')

    def test_explicit_claim_duration_is_unsupported_when_source_does_not_establish_it(self):
        _,entries=self.compile(['| August 30, 2026 | August 31, 2025','Revenue | 100 | 90'],
                              prose='Revenue was 100 for the 52 weeks ended August 30, 2026.')
        target=next(e for e in entries if e['value']=='100')
        self.assertEqual(SavedEvidence(self.folder).code_check(target)[0],'unsupported')

    def test_model_approval_cannot_override_an_ambiguous_period(self):
        rendered,_=self.compile(['| 2026 | 2025','Revenue | 100 | 90'])
        (self.folder/'report.md').write_text('Filings read: fixture\nRun time: fixture\n'+rendered)
        with contextlib.redirect_stdout(io.StringIO()): result=Verifier(self.folder,Replies()).run()
        self.assertTrue(all(m['mark']=='unsupported' for m in result['marks']))

    def test_model_wrong_mark_cannot_invent_an_ambiguous_period(self):
        rendered,entries=self.compile(['| Current | Prior','Revenue | 100 | 90'])
        (self.folder/'report.md').write_text('Filings read: fixture\nRun time: fixture\n'+rendered)
        other='Revenue was 100 on December 31, 2025.'
        (self.folder/'other.txt').write_text(other)
        alternative={'kind':'line','document':'other','line':1,'quote':other,
                     'filing':'0000000001-26-000001','period_end':'2025-12-31'}
        self.assertEqual(SavedEvidence(self.folder).check_source('100',alternative)[0],'correct')
        def reply(packet):
            return {'checks':[{'id':key,'status':'wrong','reason':'Model assumes this is last year.',
                'replacement':{'value':'100','source':alternative,'definition':'Assumed prior year'},
                'ratio_replacement':None} for key in packet['expected_output']['number_ids']]}
        with contextlib.redirect_stdout(io.StringIO()): result=Verifier(self.folder,Replies(reply)).run()
        self.assertTrue(all(m['mark']=='unsupported' and m['semantic_status']=='wrong' and m['correction'] is None
                            for m in result['marks']))

    def test_year_only_period_is_not_invented_as_december_end(self):
        _,entries=self.compile(['Revenue was 100 during 2025.'])
        target=next(e for e in entries if e['value']=='100')
        self.assertIsNone(target['source']['period_end'])
        self.assertEqual(SavedEvidence(self.folder).code_check(target)[0],'unsupported')

    def test_n00129_vs_does_not_assign_prior_year_to_current_rate(self):
        source='• The effective tax rate in 2026 was 24.7%, compared to 25.1% in 2025;'
        claim=('Net income grew 14 % to $9,226 million, or $20.76 per diluted share, '
               'reflecting higher sales, lower effective tax rate (24.7 % vs 25.1 % in 2025) '
               'and modest interest-expense growth.')
        _,entries=self.compile([CALENDAR,source],prose=claim)
        rates={e['value']:e for e in entries if e['value'] in ('24.7','25.1')}
        self.assertEqual(rates['24.7']['source']['period_end'],'2026-08-30')
        self.assertEqual(rates['25.1']['source']['period_end'],'2025-08-31')
        evidence=SavedEvidence(self.folder)
        for entry in rates.values():self.assertEqual(evidence.code_check(entry)[0],'correct')
        # No FY2026 is asserted for 24.7 in this abbreviated claim. Do not infer
        # one from the comparison's prior year; the filing establishes its FY.
        claim_period=evidence.periods.claim_period('10-K',claim,'24.7')
        self.assertEqual(claim_period['status'],'unresolved')
        self.assertFalse(claim_period['explicit_period'])

    def test_n00220_parallel_percentages_follow_paired_fiscal_years(self):
        source=('As previously reported, we increased annual membership fees in the U.S. and Canada, '
                'effective September 1, 2024. We account for membership fee revenue on a deferred basis, '
                'recognized ratably over the one-year membership period. The fee income increase accounted '
                'for approximately 30% and 40% of membership income growth during 2026 and 2025.')
        _,entries=self.compile([CALENDAR,source],prose='Membership fees accounted for 30% of growth in 2026 and 40% in 2025.')
        evidence=SavedEvidence(self.folder)
        rates={e['value']:e for e in entries if e['value'] in ('30','40')}
        self.assertEqual(rates['30']['source']['period_end'],'2026-08-30')
        self.assertEqual(rates['40']['source']['period_end'],'2025-08-31')
        for entry in rates.values():self.assertEqual(evidence.code_check(entry)[0],'correct')
        # A persisted bad annotation must not be accepted after parser repair.
        bad=deepcopy(rates['40']);bad['source']['period_end']='2026-08-30'
        self.assertEqual(evidence.code_check(bad)[0],'wrong')

    def test_two_rate_patterns_reject_explicitly_swapped_claim_years(self):
        cases=[('• The effective tax rate in 2026 was 24.7%, compared to 25.1% in 2025;',
                'The effective tax rate was 24.7% in 2025 vs 25.1% in 2026.',('24.7','25.1')),
               ('The fee income increase accounted for approximately 30% and 40% of membership income growth during 2026 and 2025.',
                'Membership fees accounted for 30% in 2025 and 40% in 2026.',('30','40'))]
        for source,claim,values in cases:
            with self.subTest(claim=claim):
                _,entries=self.compile([CALENDAR,source],prose=claim)
                for entry in entries:
                    if entry['value'] in values:self.assertEqual(SavedEvidence(self.folder).code_check(entry)[0],'wrong')

    def test_parallel_percentages_without_unique_calendar_stay_unsupported(self):
        source='The increase accounted for 30% and 40% of growth during 2026 and 2025.'
        _,entries=self.compile([source])
        for entry in entries:
            if entry['value'] in ('30','40'):self.assertEqual(SavedEvidence(self.folder).code_check(entry)[0],'unsupported')

    def test_release_highlights_bind_both_sides_using_explicit_quarter_dates(self):
        document = 'earnings_release_99_1'
        rows = [
            'The issuer announced results for its fourth quarter ended October 31, 2026.',
            "FY 2026's Fourth Quarter Financial Highlights (Compared to FY 2025's Fourth Quarter):",
            '• Operating margin was 23.0%, compared to FY 2025’s fourth quarter margin of 25.5%.',
            'Financial Highlights for the three months ended October 31, 2026 and 2025 (unaudited):',
        ]
        resolver = PeriodResolver({document: '\n'.join(rows)})
        current = resolver.bind(document, 3, '23')
        prior = resolver.bind(document, 3, '25.5')
        self.assertEqual((current['period_end'], prior['period_end']), ('2026-10-31', '2025-10-31'))
        self.assertEqual((current['duration'], prior['unit']), ('3 months', 'percent'))
        self.assertEqual(prior['evidence'], [1, 2, 3, 4])

        rows.append(rows[-1].replace('October 31', 'October 30'))
        conflicting = PeriodResolver({document: '\n'.join(rows)})
        self.assertEqual(conflicting.bind(document, 3, '23')['status'], 'unresolved')

    def test_highlights_heading_binds_current_values_but_keeps_prior_comparison(self):
        lines=[CALENDAR,'Highlights for 2026 include:',
               '• Net sales increased 10% to $297,247, compared to $270,000 in 2025;']
        _,entries=self.compile(lines)
        values={e['value']:e for e in entries}
        self.assertEqual(values['297247']['source']['period_end'],'2026-08-30')
        self.assertEqual(values['270000']['source']['period_end'],'2025-08-31')
        self.assertIn(2,[r['line'] for r in values['297247']['source']['period_evidence']])
        for e in entries:self.assertEqual(SavedEvidence(self.folder).code_check(e)[0],'correct')

    def test_highlights_heading_crosses_only_contiguous_bullets(self):
        _,entries=self.compile([CALENDAR,'Highlights for 2026 include:',
            '• Net sales increased 10%;','• Net income increased 14% to $9,226;'])
        for e in entries:self.assertEqual(SavedEvidence(self.folder).code_check(e)[0],'correct')
        _,entries=self.compile([CALENDAR,'Highlights for 2026 include:',
            '• Net sales increased 10%;','Tariff Impacts','• Refunds totaled $184.'])
        for e in entries:self.assertEqual(SavedEvidence(self.folder).code_check(e)[0],'unsupported')

    def test_highlights_requires_calendar_and_rejects_explicit_swapped_claim(self):
        _,entries=self.compile(['Highlights for 2026 include:','• Net income increased 14%.'])
        self.assertEqual(SavedEvidence(self.folder).code_check(entries[0])[0],'unsupported')
        _,entries=self.compile([CALENDAR,'Highlights for 2026 include:','• Net income increased 14%.'],
                              prose='Net income increased 14% in fiscal 2025.')
        target=next(e for e in entries if e['value']=='14')
        self.assertEqual(SavedEvidence(self.folder).code_check(target)[0],'wrong')

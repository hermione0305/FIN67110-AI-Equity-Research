"""Quotes with an ellipsis or a few dropped words: rebuild literal source text, never add a number."""
import json,tempfile,unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from period_binding import expand_ellipsis_quote,snap_quote_to_sentences,align_edge_punctuation
from quote_matching import direct_quote_matches
from research_roles import RESEARCH,PARTS,check_claim,quote_issue
from team_runtime import Coordinator

# Wording from the saved SNOW 10-K lines that kept a full report from passing review.
L191=('Our Snowflake Partner Network is comprised of system integrators, technology, software, and data providers '
      'that help broaden our distribution footprint, acquire new customers, and drive greater awareness of our platform. '
      'We are scaling the AI Data Cloud through high-impact alliances with enterprise SaaS platforms to harmonize '
      'mission-critical data, and Global System Integrators (GSIs) to drive large-scale digital transformations. '
      'Additionally, strategic partnerships with foundational model providers deliver state-of-the-art models natively '
      'within Snowflake Cortex AI. Through these high-value alliances, we seek to maintain model neutrality, enabling '
      'enterprises to securely deploy frontier models while establishing Snowflake as the trusted, independent '
      'foundation for enterprise AI.')
L191_QUOTE=('Our Snowflake Partner Network ... high‑impact alliances with enterprise SaaS platforms ... enabling '
            'enterprises to securely deploy frontier models while establishing Snowflake as the trusted, independent '
            'foundation for enterprise AI.')
L804=('Our business and financial condition have been, and may continue to be, impacted by adverse macroeconomic '
      'conditions, including inflation, high interest rates, fluctuations or volatility in capital markets or foreign '
      'currency exchange rates, tariffs and trade wars, and geopolitical and military conflicts. These conditions have '
      'caused, and may continue to cause, customers to rationalize budgets, prioritize cash flow management, including '
      'through shortened contract duration, and optimize consumption, including by reducing storage through shorter '
      'data retention policies. We are continuing to monitor the actual and potential effects of general macroeconomic '
      'conditions across our business. For additional details, see the section titled “Risk Factors.”')
# The model also dropped "including through shortened contract duration," without marking the gap.
L804_QUOTE=('Our business and financial condition have been, and may continue to be, impacted by adverse macroeconomic '
            'conditions, including inflation, high interest rates, ... customers to rationalize budgets, prioritize '
            'cash flow management, and optimize consumption.')
TWO_SENTENCES=L804.split(' We are continuing')[0]

# Wording from the saved TOL 10-K line L168: the model ended its quote with a full stop where the line has a comma.
TOL_L168=('Our business is subject to many risks, including risks associated with obtaining the necessary approvals on a '
          'property and completing the land improvements on it. In order to reduce the financial risk associated with land '
          'acquisitions and holdings and to more efficiently manage our capital, where practicable, we enter into option '
          'agreements (also referred to herein as \u201cland purchase contracts,\u201d \u201cpurchase agreements,\u201d or '
          '\u201coptions\u201d) to purchase land on a non-recourse basis, thereby limiting our financial exposure to amounts '
          'expended in obtaining any necessary governmental approvals, the costs incurred in the planning and design of the '
          'community, and, in some cases, some or all of the cost of the option (also referred to as \u201cdeposits\u201d). '
          'Option agreements enable us to obtain necessary governmental approvals before we acquire title to the land.')
TOL_QUOTE=('In order to reduce the financial risk associated with land acquisitions and holdings and to more efficiently '
           'manage our capital, where practicable, we enter into option agreements (also referred to herein as '
           '\u201cland purchase contracts,\u201d \u201cpurchase agreements,\u201d or \u201coptions\u201d) to purchase land on a '
           'non-recourse basis, thereby limiting our financial exposure to amounts expended in obtaining any necessary '
           'governmental approvals.')


class ExpandEllipsisTests(unittest.TestCase):
    def test_saved_l191_quote_becomes_one_literal_excerpt(self):
        literal=expand_ellipsis_quote(L191,L191_QUOTE)
        self.assertTrue(literal.startswith('Our Snowflake Partner Network is comprised'))
        self.assertTrue(literal.endswith('foundation for enterprise AI.'))
        self.assertTrue(direct_quote_matches(literal,L191))

    def test_ellipsis_character_works_like_three_dots(self):
        self.assertEqual(expand_ellipsis_quote(L191,L191_QUOTE.replace('...','…')),expand_ellipsis_quote(L191,L191_QUOTE))

    def test_quote_that_also_dropped_words_without_a_marker_is_not_expanded(self):
        self.assertIsNone(expand_ellipsis_quote(L804,L804_QUOTE))

    def test_digit_in_skipped_text_blocks_expansion(self):
        line='Revenue grew in the quarter. Margin was 5 percent. Cash rose.'
        self.assertIsNone(expand_ellipsis_quote(line,'Revenue grew in the quarter. ... Cash rose.'))
        self.assertEqual(expand_ellipsis_quote('Revenue grew in the quarter. Margin was wide. Cash rose.',
                                               'Revenue grew in the quarter. ... Cash rose.'),
                         'Revenue grew in the quarter. Margin was wide. Cash rose.')

    def test_wrong_order_repeated_part_and_missing_ellipsis_are_not_expanded(self):
        line='Revenue grew. Margin was wide. Cash rose.'
        self.assertIsNone(expand_ellipsis_quote(line,'Cash rose. ... Revenue grew.'))
        self.assertIsNone(expand_ellipsis_quote('Cash rose. Cash rose.','Cash rose. ... Cash rose.'))
        self.assertIsNone(expand_ellipsis_quote(line,'Revenue grew. Cash rose.'))
        self.assertIsNone(expand_ellipsis_quote(line,'Revenue grew. ... Costs fell.'))


class SnapToSentencesTests(unittest.TestCase):
    def test_saved_l804_quote_becomes_the_two_source_sentences_it_came_from(self):
        literal=snap_quote_to_sentences(L804,L804_QUOTE)
        self.assertEqual(literal,TWO_SENTENCES)
        self.assertTrue(direct_quote_matches(literal,L804))

    def test_one_dropped_word_inside_one_sentence_is_restored(self):
        line='Revenue grew because customers expanded their usage of the platform. Cash rose.'
        self.assertEqual(snap_quote_to_sentences(line,'Revenue grew because customers expanded usage of the platform.'),
                         'Revenue grew because customers expanded their usage of the platform.')

    def test_a_number_that_the_quote_does_not_have_blocks_the_snap(self):
        line='Revenue grew because customers expanded their usage of the platform. Cash rose by 5 percent. Costs fell.'
        self.assertIsNone(snap_quote_to_sentences(line,'Revenue grew because customers expanded their usage of the platform. ... Costs fell.'))
        self.assertIsNone(snap_quote_to_sentences('Revenue grew 12 percent because customers expanded their usage.','Revenue grew because customers expanded their usage.'))
        self.assertEqual(snap_quote_to_sentences('Revenue grew 12 percent because customers expanded their usage. Cash rose.',
                                                 'Revenue grew 12 percent because customers expanded usage.'),
                         'Revenue grew 12 percent because customers expanded their usage.')

    def test_paraphrase_wrong_order_tiny_part_and_long_span_are_refused(self):
        line='Revenue grew because customers expanded their usage. Margin was wide. Cash rose steadily. Costs fell sharply.'
        self.assertIsNone(snap_quote_to_sentences(line,'Sales increased since clients broadened consumption of the service.'))
        self.assertIsNone(snap_quote_to_sentences(line,'Cash rose steadily. ... Revenue grew because customers expanded their usage.'))
        self.assertIsNone(snap_quote_to_sentences(line,'Revenue grew because customers expanded their usage. ... Costs'))
        self.assertIsNone(snap_quote_to_sentences(line,'Revenue grew because customers expanded their usage. ... Costs fell sharply.'))
        self.assertIsNone(snap_quote_to_sentences('',L804_QUOTE))

    def test_a_part_that_fits_two_sentences_equally_is_refused(self):
        line='Customers rationalize budgets and optimize consumption. Customers rationalize budgets and optimize consumption.'
        self.assertIsNone(snap_quote_to_sentences(line,'Customers rationalize budgets and optimize consumption.'))


class AlignEdgePunctuationTests(unittest.TestCase):
    def test_saved_tol_l168_quote_gets_the_saved_ending(self):
        self.assertFalse(direct_quote_matches(TOL_QUOTE,TOL_L168))
        literal=align_edge_punctuation(TOL_L168,TOL_QUOTE)
        self.assertEqual(literal,TOL_QUOTE.rstrip('.'))
        self.assertTrue(literal.endswith('governmental approvals'))
        self.assertTrue(direct_quote_matches(literal,TOL_L168))

    def test_other_closing_punctuation_and_a_trailing_space_also_align(self):
        for ending in ('.',';',' .','!','?  '):
            with self.subTest(ending=ending):
                self.assertEqual(align_edge_punctuation(TOL_L168,TOL_QUOTE.rstrip('.')+ending),TOL_QUOTE.rstrip('.'))

    def test_a_dropped_or_changed_word_is_not_aligned(self):
        self.assertIsNone(align_edge_punctuation(TOL_L168,TOL_QUOTE.replace('any necessary','necessary')))
        self.assertIsNone(align_edge_punctuation(TOL_L168,TOL_QUOTE.replace('reduce','lower')))

    def test_a_different_number_is_not_aligned(self):
        line='Revenue was $5 million in the quarter, up from last year.'
        self.assertEqual(align_edge_punctuation(line,'Revenue was $5 million in the quarter.'),'Revenue was $5 million in the quarter')
        self.assertIsNone(align_edge_punctuation(line,'Revenue was $6 million in the quarter.'))

    def test_a_short_quote_a_repeated_quote_and_a_quote_without_punctuation_are_refused(self):
        self.assertIsNone(align_edge_punctuation(TOL_L168,'governmental approvals.'))
        self.assertIsNone(align_edge_punctuation('Revenue grew, and costs fell sharply.','Revenue grew.'))
        self.assertEqual(align_edge_punctuation('Revenue grew, and costs fell sharply.','Revenue grew, and costs.'),'Revenue grew, and costs')
        self.assertIsNone(align_edge_punctuation('cash rose in the quarter, and cash rose in the quarter, again.','cash rose in the quarter.'))
        self.assertIsNone(align_edge_punctuation(TOL_L168,TOL_QUOTE.rstrip('.')))


class RepairFeedbackTests(unittest.TestCase):
    SOURCES={'10-K:L191':{'source_id':'10-K:L191','kind':'line','quote':L191}}

    def issues(self,quote):
        claim={'text':'Partners broaden the ecosystem.','evidence':[{'source_id':'10-K:L191','quote':quote}]}
        return check_claim(claim,self.SOURCES,set(self.SOURCES),RESEARCH)

    def test_feedback_tells_the_analyst_to_quote_contiguous_text_without_an_ellipsis(self):
        message=self.issues(L191_QUOTE)[0]
        self.assertIn('A quote is absent from the assigned source line or source record: 10-K:L191',message)
        self.assertIn('ellipsis',message);self.assertIn('contiguous',message)

    def test_feedback_for_altered_words_names_the_defect_without_the_ellipsis_text(self):
        message=quote_issue('10-K:L191','Our Snowflake Partner Network is a network.')
        self.assertIn('not an exact contiguous excerpt',message);self.assertNotIn('ellipsis',message)
        self.assertEqual(quote_issue('10-K:L191',''),'A quote is absent from the assigned source line or source record: 10-K:L191')

    def test_exact_sentence_passes(self):
        self.assertEqual(self.issues(L191.split('. ')[0]+'.'),[])

    def digit_issues(self,text):
        claim={'text':text,'evidence':[{'source_id':'10-K:L191','quote':L191.split('. ')[0]+'.'}]}
        return [i for i in check_claim(claim,self.SOURCES,set(self.SOURCES),RESEARCH) if i.startswith('Put numbers')]

    def test_form_name_in_claim_prose_is_named_in_the_feedback(self):
        message=self.digit_issues('Monitor the next 10-K for changes in renewals.')[0]
        self.assertIn('found: 10-K',message)
        self.assertIn('"annual report"',message)

    def test_every_digit_token_is_listed_once(self):
        message=self.digit_issues('Growth of 35% beat the 10-K and 10-K again.')[0]
        self.assertIn('found: 35%, 10-K.',message)

    def test_claim_without_digits_has_no_digit_issue(self):
        self.assertEqual(self.digit_issues('Monitor the next annual report for changes in renewals.'),[])


def coordinator(folder,line_id,line,output):
    sources={line_id:{'source_id':line_id,'kind':'line','document':'10-K','filing':'0001','quote':line}}
    c=object.__new__(Coordinator)
    c.bundle=SimpleNamespace(sources=sources,groups={'all':list(sources)})
    c.desk=SimpleNamespace(args=SimpleNamespace(mode='annual'),folder=lambda:folder)
    c.plan={RESEARCH:{'context':['all']}};c.outputs={};c.packet=lambda *args:{}
    c.calls=SimpleNamespace(call=lambda *args,**kwargs:deepcopy(output))
    return c


def one_claim(title,line_id,quote):
    return {'parts':[{'title':title,'claims':[{'text':'A qualitative claim.','calculation_ids':[],
            'evidence':[{'source_id':line_id,'quote':quote}]}]}]}


class AnalystAdapterTests(unittest.TestCase):
    def run_analyst(self,line_id,line,quote,title):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);c=coordinator(folder,line_id,line,one_claim(title,line_id,quote));c.analyst(RESEARCH)
            saved=folder/'research_analyst_literal_quotes_initial.json'
            log=json.loads(saved.read_text())['restorations'] if saved.exists() else None
            return c.outputs[RESEARCH]['parts'][0]['claims'][0]['evidence'][0]['quote'],log

    def test_analyst_expands_an_ellipsis_quote_and_logs_why(self):
        quote,log=self.run_analyst('10-K:L191',L191,L191_QUOTE,PARTS[3])
        self.assertTrue(quote.startswith('Our Snowflake Partner Network is comprised'))
        self.assertTrue(direct_quote_matches(quote,L191))
        self.assertEqual(log[0]['reason'],'ellipsis_expanded_to_contiguous_source_text')
        self.assertEqual(log[0]['submitted_quote'],L191_QUOTE)

    def test_analyst_snaps_the_l804_quote_to_source_sentences_and_logs_why(self):
        quote,log=self.run_analyst('10-K:L804',L804,L804_QUOTE,PARTS[0])
        self.assertEqual(quote,TWO_SENTENCES)
        self.assertEqual(log[0]['reason'],'quote_snapped_to_source_sentences')
        self.assertEqual(log[0]['submitted_quote'],L804_QUOTE)

    def test_analyst_aligns_the_tol_l168_ending_and_logs_why(self):
        quote,log=self.run_analyst('10-K:L168',TOL_L168,TOL_QUOTE,PARTS[3])
        self.assertEqual(quote,TOL_QUOTE.rstrip('.'))
        self.assertTrue(direct_quote_matches(quote,TOL_L168))
        self.assertEqual(log[0]['reason'],'trailing_punctuation_aligned_to_source')
        self.assertEqual(log[0]['submitted_quote'],TOL_QUOTE)

    def test_analyst_leaves_a_changed_word_for_the_manager_to_reject(self):
        changed=TOL_QUOTE.replace('reduce','lower')
        quote,log=self.run_analyst('10-K:L168',TOL_L168,changed,PARTS[3])
        self.assertEqual(quote,changed);self.assertIsNone(log)

    def test_analyst_leaves_a_paraphrase_for_the_manager_to_reject(self):
        paraphrase='Weak economic conditions have made customers cut budgets and slow their usage.'
        quote,log=self.run_analyst('10-K:L804',L804,paraphrase,PARTS[0])
        self.assertEqual(quote,paraphrase);self.assertIsNone(log)

    def test_analyst_does_not_log_a_quote_that_was_already_literal(self):
        sentence=L804.split('. ')[0]+'.'
        quote,log=self.run_analyst('10-K:L804',L804,sentence,PARTS[0])
        self.assertEqual(quote,sentence);self.assertIsNone(log)


if __name__=='__main__':
    unittest.main()

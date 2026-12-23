import unittest
from unittest.mock import Mock

import core
from legal_retrieval import legal_answer, source_index


class LegalRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.consumer = core.offline_intake(
            'On 2 July 2025 I bought a TV from a seller and later reported a defect.', '')
        self.food = core.offline_intake(
            'On 2 July 2025 I bought food from a restaurant and became ill.', '')

    def test_reviewed_answers_include_canonical_text(self):
        for record, question, expected, passage in (
            (self.consumer, 'How long do I have to file a consumer complaint?', 'cpa-69', 'two years'),
            (self.consumer, 'Can I get a refund or replacement?', 'cpa-39', 'return to the complainant the price'),
            (self.food, 'Can the purchaser get a food sample tested?', 'fssa-40', 'time of purchase'),
            (self.food, 'Can I get compensation for food poisoning?', 'fssa-65', 'injury'),
            (self.food, 'Can contaminated food be recalled from shops?', 'fssa-28', 'withdraw'),
            (self.food, 'What punishment applies for food poisoning?', 'fssa-59', 'three months'),
        ):
            with self.subTest(question=question):
                answer = legal_answer(question, record)
                self.assertEqual(answer['mode'], 'Reviewed answer')
                source, = answer['sources']
                canonical = source_index()[0][expected]
                self.assertEqual(source['id'], expected)
                self.assertEqual(source['url'], canonical['url'])
                self.assertIn(passage, ' '.join(source['quote'].split()))
                self.assertIn(source['quote'].removesuffix(' …'), canonical['text'])

    def test_exact_reference_and_unsupported_requests(self):
        answer = legal_answer('What is section 2(7) of the Consumer Protection Act?', self.consumer)
        self.assertEqual([source['id'] for source in answer['sources']], ['cpa-2-7'])
        for question in ('What does Section 999 of the Consumer Protection Act say?',
                         'What is the GST rate on televisions?',
                         'Does Article 21 apply?',
                         'Which commission has pecuniary jurisdiction?',
                         'What is section 59?',
                         'Will I win my case?',
                         'Find judgments on this dispute.'):
            with self.subTest(question=question):
                self.assertEqual(legal_answer(question, self.consumer)['sources'], [])
        self.assertEqual(legal_answer('What is the time limit for filing after food poisoning?', self.food)['sources'], [])

    def test_historical_amended_text_is_withheld(self):
        question = 'Explain Section 59 of the Food Safety and Standards Act.'
        older = core.offline_intake('On 7 November 2023 I bought food from a restaurant.', '')
        undated = core.offline_intake('I bought food from a restaurant.', '')
        self.assertEqual(legal_answer(question, older)['sources'], [])
        self.assertEqual(legal_answer(question, undated)['mode'], 'Check the incident date')
        self.assertEqual(legal_answer(question, self.food)['sources'][0]['amendment']['effective_from'],
                         '8 November 2023')

    def test_model_can_select_only_a_retrieved_passage(self):
        question = 'What are the duties of a food analyst?'
        chooser = Mock(return_value=1)
        answer = legal_answer(question, self.food, chooser)
        asked, shortlist = chooser.call_args.args
        self.assertEqual(asked, question)
        self.assertEqual(answer['sources'], shortlist[:1])
        self.assertEqual(answer['mode'], 'Self-hosted passage selection')
        fallback = legal_answer(question, self.food, Mock(return_value=999))
        self.assertEqual(fallback['sources'][0]['id'], 'fssa-46')
        self.assertEqual(fallback['mode'], 'Retrieved source')
        abstention = legal_answer(question, self.food, Mock(return_value=0))
        self.assertEqual(abstention['sources'], [])

    def test_clear_statutory_heading_match_does_not_require_model(self):
        chooser = Mock(return_value=0)
        answer = legal_answer('How does licensing and registration of food businesses work?', self.food, chooser)
        self.assertEqual([source['id'] for source in answer['sources']], ['fssa-31'])
        chooser.assert_not_called()

"""Regression scenarios for the Consumer Protection Act graph."""
import unittest

import core
from consumer_graph import graph, paragraphs
from legal_retrieval import legal_answer


SCENARIOS = [
    ("I bought a refrigerator which caught fire and burnt my kitchen. The seller says only the manufacturer is responsible.","Can I claim product liability against both the seller and manufacturer?",[86,84,87,2]),
    ("I bought a drill for my shop and used it myself to earn a livelihood. The trader says it was commercial.","Am I a consumer if I am self-employed?",[2]),
    ("We signed a settlement through mediation and the District Commission recorded it.","Can I appeal the District Commission order after mediation?",[41,80,81]),
    ("My consumer complaint was filed late after hospitalisation.","Can a delay beyond the two year limitation period be excused?",[69]),
    ("The seller sold a battery with no warnings and I modified it before it exploded.","Can the seller be liable for missing warnings if I modified the product?",[86,87]),
    ("A consumer commission admitted my complaint over a disputed defect.","What happens when laboratory testing is required for the defect?",[38,39]),
    ("A seller ignored a final consumer commission order to refund me.","How do I enforce the order and what happens for non-compliance?",[71,72,73]),
    ("An online seller advertised a cure that failed.","What can the Central Authority do about a misleading advertisement?",[21,2,24]),
    ("Only the faulty product itself was damaged.","What does harm mean for a product liability claim under the Consumer Protection Act?",[2,82]),
    ("My consumer complaint concerns several terms imposed by a seller.","What is an unfair contract?",[2]),
    ("My consumer complaint is before the State Commission.","Does Section 49 of the Consumer Protection Act apply the District Commission procedure?",[49,35,38]),
    ("A consumer product injured me.","What does Section 87(2)(a) of the Consumer Protection Act say?",[87])]


class ConsumerGraphTests(unittest.TestCase):
    def test_complete_hierarchy(self):
        index = graph()
        for section in index.sections.values():
            chunks = list(paragraphs(section))
            self.assertEqual('\n\n'.join(text for _, text in chunks), section['text'])
            for path, text in chunks:
                self.assertIn(text, index.nodes[path])
        self.assertEqual(len(index.definitions), 47)
        self.assertFalse(index.edges.get('2(21)'))
        self.assertFalse(index.edges.get('107(3)'))
        self.assertIn('workplace', index.nodes['87(2)(a)'])
        self.assertIn('warnings', index.nodes['86(e)'])
        self.assertIn('commercial', index.nodes['2(22)'])

    def test_multistep_scenarios(self):
        for story, query, expected in SCENARIOS:
            with self.subTest(query=query):
                result = legal_answer(query, core.offline_intake(story, ''))
                actual = {int(row['id'].split('-')[1]) for row in result['sources']}
                self.assertTrue(set(expected) <= actual, actual)
                for row in result['sources']:
                    self.assertIn(row.get('focus', ''), row['quote'])

    def test_clause_and_version_handling(self):
        record = core.offline_intake('I bought a machine from a seller in Pune.', '')
        for query, expected in [
            ('Which section defines unfair trade practice?', 'cpa-2-47'),
            ('What is the meaning of deficiency in service?', 'cpa-2-11'),
            ('Who appoints the Chief Commissioner under the Consumer Protection Act?', 'cpa-10'),
            ('Explain section 39(1)(c) of the Consumer Protection Act.', 'cpa-39-1-c'),
        ]:
            with self.subTest(query=query):
                self.assertEqual(legal_answer(query, record)['sources'][0]['id'], expected)
        for query in ('Explain section 39(1)(z) of the Consumer Protection Act',
                      'Explain section 69 of the Consumer Protection Act for 3 March 2018',
                      'What are the rules for an income tax refund?',
                      'Can I claim a refund under EU law?'):
            self.assertEqual(legal_answer(query, record)['sources'], [])

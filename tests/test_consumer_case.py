import unittest
from pathlib import Path

import core
from consumer_case import consumer_plan
from consumer_graph import graph


def review(*events, notes=(), stage='starting', date='2026-03-05', docs=(), conflicts=()):
    record = core.validate_record(dict(
        goal='I want a refund.', summary='Account', location='Pune', questions=[],
        events=[dict(description=e, date=date, basis='Reported') for e in events],
        evidence=list(notes), contradictions=list(conflicts)))
    return consumer_plan(record, docs, {'stage':stage})


class ConsumerPlanTests(unittest.TestCase):
    def test_cross_links_and_promise(self):
        result = review('I bought a laptop through an online marketplace.',
                        'The laptop stopped working.', 'The seller promised a replacement.',
                        notes=['I have the invoice.', 'Technician report', 'No warranty email'])
        self.assertEqual(result['parties'], ['Seller', 'Marketplace'])
        self.assertEqual([i['events'] for i in result['issues']], [[1], [2], [3]])
        self.assertEqual([i['notes'] for i in result['issues']], [[1], [2], []])
        self.assertIn('replacement arrived', result['steps'][0])
        self.assertIn(['defect', 'check provision', '2(10)'], result['edges'])
        self.assertIn(['N2', 'reported for', 'defect'], result['edges'])
        for path, src in result['sections'].items():
            self.assertIn(path, graph().nodes)
            self.assertEqual(src['section'], 'Section ' + path)
            self.assertTrue(src['url'].startswith('https://'))

    def test_disputed_and_missing(self):
        r = review('I purchased a phone.', 'The seller claims the phone was damaged by me.',
                   notes=['I lost the invoice.', 'Unrelated receipt for another purchase.'])
        self.assertEqual(r['issues'][0]['status'], 'Evidence gap')
        self.assertEqual(r['issues'][1]['status'], 'Check disputed facts')
        self.assertIn('disputed', r['steps'][0])

    def test_page_is_only_a_possible_match(self):
        docs = core.document_passages([dict(document='D1', page=1, text='Invoice for blue travel kettle model K78.'),
                                       dict(document='D2', page=1, text='Invoice for red desk fan.')])
        r = review('I purchased a blue travel kettle model K78.', 'The seller refused a refund.', docs=docs)
        self.assertEqual(r['issues'][0]['status'], 'Possible page match')
        self.assertEqual([p['ref'] for p in r['issues'][0]['pages']], ['[D1 p.1]'])
        self.assertFalse(r['issues'][1]['pages'])

    def test_stages(self):
        for stage, term in [('reported','acknowledgement'),('notice','deadline'),('hearing','hearing'),('decision','order')]:
            with self.subTest(stage=stage):
                p=review('I paid the seller.', 'The phone was never delivered.', stage=stage)
                self.assertIn(term,p['steps'][0])
                self.assertEqual(len(p['steps']),1)
                self.assertIn('2(11)',p['sections'])

    def test_route_exceptions(self):
        old=review('I bought a faulty battery.', date='2019-03-03')
        self.assertFalse(old['sections'])
        for text,flag in [('I purchased faulty goods for resale.', 'consumer status'),
                          ('The seller refunded in full.', 'full refund')]:
            r=review(text)
            self.assertIn(flag,' '.join(r['flags']))
            self.assertEqual(len(r['steps']),1)
        self.assertIsNone(review('I paid the landlord a deposit.'))
        self.assertIsNone(review('My phone was stolen.'))

    def test_mixed_advertising_and_injury(self):
        r=review('I purchased a battery advertised as safe.', 'The battery exploded and injured me.', date=None)
        self.assertTrue({'2(28)','83','2(22)'}.issubset(r['sections']))
        self.assertIn('missing dates',' '.join(r['flags']))
        self.assertNotIn('83', review('I bought a defective battery.')['sections'])

    def test_assignment_routing(self):
        source=next(Path('submission/raw-outputs').glob('*20*.md'))
        cases=source.read_text(encoding='utf-8-sig').split('### Case description')[1:]
        self.assertEqual(len(cases),20)
        plans={}
        for n, case in enumerate(cases,1):
            record=core.intake(case.split('### Evidence')[0].strip(),use_live=False)
            plan=consumer_plan(record,[],{})
            if plan:
                plans[n]=plan
        self.assertEqual(set(plans),{2,3})
        self.assertIn('other exposures',' '.join(plans[2]['flags']))
        self.assertIn('2(10)',plans[3]['sections'])

    def test_additional_routing(self):
        cases = [
            ('I booked a flight. The airline cancelled the flight. I want my money back.', 'service'),
            ('I paid for a sofa. The courier marked it delivered but I never got it. I want my money back.', 'service'),
            ('I bought a phone from a seller. My phone was stolen. I want the police to investigate.', None),
            ('I paid an electrician to fix the wiring. He did not complete the work. I want reimbursement.', 'service'),
            ('I bought a laptop for my own use. It stopped working. The seller says the warranty expired. I need a replacement.', 'defect'),
            ('I paid a deposit to a landlord and I want a refund.', None),
            ('I paid a friend to repay a personal loan. I asked for a refund of an extra payment.', None),
            ('I bought a refrigerator for resale. It broke after three days. I want a refund.', 'defect'),
            ('I ordered a bag online and paid in full. A different item arrived. I want a replacement.', 'service'),
            ('I paid for a subscription. I was charged twice. I want a refund.', 'service'),
        ]
        for story, expected in cases:
            with self.subTest(story=story):
                plan=consumer_plan(core.intake(story,use_live=False),[],{})
                if expected:
                    self.assertIn(expected,[i['id'] for i in plan['issues']])
                else:
                    self.assertIsNone(plan)

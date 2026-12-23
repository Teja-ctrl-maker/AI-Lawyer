import copy
from pathlib import Path
import unittest

import core
from consumer_case import consumer_plan
from consumer_graph import graph
from hypotheses import hypotheses


def review(story, stage='starting', contradictions=()):
    record=core.intake(story, use_live=False)
    record['contradictions']=list(contradictions)
    before=copy.deepcopy(record)
    procedure={'stage':stage,'details':''}
    analysis,sources=core.analyse(record, procedure=procedure, use_live=False)
    analysis.update(consumer_case=consumer_plan(record,[],procedure),procedure=procedure)
    result=hypotheses(record,analysis,sources)
    assert record == before
    return result


def keys(report):
    return {row['key'] for row in report['items']}


class HypothesisTests(unittest.TestCase):
    def test_independent_service_and_remedy(self):
        r=review('I bought a defective laptop. The seller promised a replacement. The repair failed.')
        self.assertTrue({'cause','independent_service','remedy'} <= keys(r))
        row=next(i for i in r['items'] if i['key']=='independent_service')
        self.assertEqual([s['section'] for s in row['sources']],['Section 2(42)','Section 2(11)'])
        self.assertIn(3,row['events'])
        self.assertTrue(r['unknown_dates'])

    def test_stages(self):
        text='On 7 May 2022 I bought a broken phone from a seller and demanded a refund.'
        self.assertEqual(review(text)['items'][0]['key'],'time')
        self.assertEqual(review(text,'decision')['items'][0]['key'],'order')
        self.assertNotIn('order',keys(review(text,'hearing')))
        self.assertNotIn('independent_service',keys(review(text)))

    def test_old_law_and_conflicting_versions(self):
        r=review('On 1 June 2018 I bought a defective phone from a seller.',contradictions=['Two invoice dates.'])
        self.assertTrue(r['historical'])
        self.assertEqual(keys(r),{'conflict'})
        self.assertFalse(r['items'][0]['sources'])
        self.assertNotIn('bns-303',keys(review('On 1 June 2018 my phone was stolen.')))

    def test_unverified_or_excluded_laws(self):
        record=core.intake('My phone was stolen.',use_live=False)
        src=next(s for s in core.sources() if s['id']=='bns-303')
        result=hypotheses(record,dict(procedure={'stage':'starting'},laws=[
            dict(source_id='bns-303',support='unsupported'),
            dict(source_id='invented',support='supported')]),[src])
        self.assertEqual(keys(result),{'facts'})

    def test_assignment(self):
        cases=next(Path('submission/raw-outputs').glob('*20*.md')).read_text(encoding='utf-8-sig').split('### Case description')[1:]
        self.assertEqual(len(cases),20)
        allowed={(s['title'],s['section'],s['url']) for s in core.sources()}
        expected={2:'harm',3:'cause',4:'sequence',6:'identity',7:'attribution',8:'sra-5',
                  11:'payment',12:'terms',14:'authenticity',15:'terms',16:'authenticity',17:'payment'}
        for n,case in enumerate(cases,1):
            result=review(case.split('### Evidence')[0].strip())
            with self.subTest(n=n):
                if n in expected:
                    self.assertIn(expected[n],keys(result))
                if n==15:
                    self.assertNotIn('sequence',keys(result))
                if n==16:
                    self.assertIn('Never create',result['items'][0]['check'])
                self.assertTrue(result['items'])
                for row in result['items']:
                    self.assertTrue(row['argument'] and row['objection'] and row['check'])
                    for s in row['sources']:
                        if (s['title'],s['section'],s['url']) not in allowed:
                            official=graph().expand([s['section'].removeprefix('Section ')])[0]
                            self.assertEqual(s,{k:official[k] for k in s})

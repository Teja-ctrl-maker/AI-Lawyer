import io
import unittest
from xml.etree import ElementTree
from zipfile import ZipFile

import core
from specialist_pleadings import SPECIAL


class FormalDraftTests(unittest.TestCase):
    def test_court_routes_and_separate_remedies(self):
        for kind in ('Criminal appeal to Court of Session', 'Criminal appeal to High Court'):
            spec = SPECIAL[kind]
            self.assertEqual(spec['stages'], ('decision',))
            self.assertIn('423', spec['law'])
            self.assertIn('custody', spec['fields'])
            self.assertIn('531', spec['check'])
        self.assertIn('482(4)', SPECIAL['Anticipatory bail']['check'])
        self.assertNotIn('starting', SPECIAL['Regular bail in custody']['stages'])
        for name, field in [('Mandamus', 'duty'), ('Certiorari', 'challenged'), ('Habeas corpus', 'detention')]:
            spec = SPECIAL['Writ of ' + name]
            self.assertIn(field, spec['fields'])
            self.assertIn('remedies', spec['fields'])
            self.assertEqual(spec['target'], 'High Court')
            self.assertIn('Article 226', spec['law'])

    def test_each_route_and_export(self):
        for kind, spec in SPECIAL.items():
            for stage in spec['stages']:
                for route in spec['routes']:
                    with self.subTest(kind=kind, stage=stage, route=route):
                        analysis = {'procedure': {'stage': stage, 'details': 'Order received'}}
                        options = dict(kind=kind, route=route, checked_route=spec['check'], grounds='First ground\nSecond ground',
                                       question='Which legal test applies?', enclosures='Order\nInvoice',
                                       facts='Paid for repairs', balance='500 & costs', demand='Specific relief')
                        draft = core.draft({}, analysis, options)
                        for part in (spec['title'], spec['law'], 'Annexure 2', 'Specific relief', 'Order received'):
                            self.assertIn(part, draft)
                        if 'grounds' in spec['fields']:
                            self.assertIn('1. First ground\n\n2. Second ground', draft)
                        with ZipFile(io.BytesIO(core.docx_bytes(draft))) as doc:
                            xml = ElementTree.fromstring(doc.read('word/document.xml'))
                            if 'execution application' in kind:
                                self.assertGreaterEqual(len(xml.findall('.//{*}tr')), 10)
                                self.assertIn('500 & costs', ''.join(xml.itertext()))
                        with self.assertRaises(ValueError):
                            core.draft({}, analysis, dict(options, route='Other court'))
                        with self.assertRaises(ValueError):
                            core.draft({}, {'procedure': {'stage': 'unknown'}}, options)
                        if spec['check']:
                            with self.assertRaises(ValueError):
                                core.draft({}, analysis, dict(options, checked_route=''))
                        if 'question' in spec['fields']:
                            with self.assertRaises(ValueError):
                                core.draft({}, analysis, dict(options, question='  '))

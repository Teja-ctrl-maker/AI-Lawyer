import io
import json
import unittest
from unittest.mock import patch
from wsgiref.util import setup_testing_defaults
from zipfile import ZipFile

import core
import hosted


class HostedDemoTests(unittest.TestCase):
    origin = 'https://case-companion.onrender.com'

    def test_railway_domain_configures_public_https_origin(self):
        with patch.dict('os.environ', {'RAILWAY_PUBLIC_DOMAIN': 'case-companion.up.railway.app',
                                       'PORT': '8080'}, clear=True):
            self.assertEqual(hosted.configured_origin(), 'https://case-companion.up.railway.app')

    def test_hosted_live_ai_needs_switch_and_provider_settings(self):
        request = object.__new__(hosted.HostedRequest)
        with patch.dict('os.environ', {'CASE_COMPANION_LIVE_AI': '1',
                                       'LAWYER_API_BASE': 'https://openrouter.ai/api/v1',
                                       'LAWYER_MODEL': 'openai/gpt-4o',
                                       'LAWYER_API_KEY': 'test-only-not-a-real-key'}, clear=True):
            self.assertTrue(request.live_enabled())
        with patch.dict('os.environ', {'CASE_COMPANION_LIVE_AI': '1'}, clear=True):
            self.assertFalse(request.live_enabled())

    def test_hosted_live_ai_has_no_guest_call_cap(self):
        request = object.__new__(hosted.HostedRequest)
        self.assertIsNone(request.reserve_live_calls('expired-or-new-guest', 10_000))

    def call(self, app, path, payload=None, *, host='case-companion.onrender.com', origin=None):
        environ = {}
        setup_testing_defaults(environ)
        environ.update(PATH_INFO=path, HTTP_HOST=host)
        if origin:
            environ['HTTP_ORIGIN'] = origin
        if payload is not None:
            body = json.dumps(payload).encode()
            environ.update(REQUEST_METHOD='POST', CONTENT_LENGTH=str(len(body)),
                           CONTENT_TYPE='application/json')
            environ['wsgi.input'] = io.BytesIO(body)
        response = []
        body = b''.join(app(environ, lambda status, headers: response.extend((status, dict(headers)))))
        return int(response[0].split()[0]), response[1], body

    def test_hosted_guest_workflow_without_account_or_model_service(self):
        app = hosted.create_app(self.origin)
        self.assertEqual(self.call(app, '/healthz')[0], 200)
        self.assertEqual(self.call(app, '/', host='unknown.example')[0], 403)
        self.assertEqual(self.call(app, '/api/guest', {}, origin='https://unknown.example')[0], 403)
        with patch('server.accounts.register') as register, patch('core.model_json') as model:
            self.assertEqual(self.call(app, '/api/register', {}, origin=self.origin)[0], 404)
            register.assert_not_called()
            status, _, raw = self.call(app, '/api/config')
            self.assertEqual(status, 200)
            self.assertIs(json.loads(raw)['accounts'], False)
            self.assertIs(json.loads(raw)['live'], False)
            self.assertEqual(json.loads(raw)['build'], core.BUILD_ID)

            def post(path, payload):
                status, headers, body = self.call(app, '/api/' + path, payload, origin=self.origin)
                self.assertEqual(status, 200, body)
                self.assertEqual(headers['Cache-Control'], 'no-store')
                return body

            guest = json.loads(post('guest', {}))['guest']
            try:
                payload = {'guest': guest}
                intake = json.loads(post('intake', {**payload, 'story': core.DEMO_STORY,
                                                    'live_consent': True}))
                self.assertEqual(intake['mode'], 'Offline extraction')
                payload['id'] = intake['id']
                post('confirm', {**payload, 'record': intake['record']})
                post('analyse', {**payload, 'live_consent': True})
                post('draft', {**payload, 'options': {'kind': 'Consumer commission complaint'}})
                with ZipFile(io.BytesIO(post('export', payload))) as docx:
                    self.assertIn(b'CONSUMER COMPLAINT', docx.read('word/document.xml'))
                model.assert_not_called()
            finally:
                post('guest-end', {'guest': guest})

    def test_chatgpt_handoff_keeps_the_draft_in_its_original_session(self):
        app = hosted.create_app(self.origin)

        def post(path, payload, expected=200):
            status, headers, body = self.call(app, '/api/' + path, payload, origin=self.origin)
            self.assertEqual(status, expected, body)
            self.assertEqual(headers['Cache-Control'], 'no-store')
            return json.loads(body)

        owner = {'guest': post('guest', {})['guest']}
        other = {'guest': post('guest', {})['guest']}
        story = 'On 8 March 2026 the kettle stopped working. I bought it on 6 March 2026.'
        try:
            with patch('core.model_json') as model:
                started = post('chat-handoff/start', owner | {'story': story})
                access = {'code': started['code']}
                self.assertEqual(post('chat-handoff/read', access)['case_input']['story'], story)
                self.assertTrue(post('chat-handoff/receive', owner)['pending'])
                post('chat-handoff/receive', other, 404)
                record = core.offline_intake(story, '')
                record['events'][0]['basis'] = '[D9 p.1]'
                post('chat-handoff/submit', access | {'record': record}, 400)
                record['events'][0]['basis'] = 'Reported account'
                post('chat-handoff/submit', access | {'record': record})
                post('chat-handoff/read', access, 404)
                post('chat-handoff/submit', access | {'record': record}, 404)
                draft = post('chat-handoff/receive', owner)
                case = owner | {'id': draft['id']}
                post('analyse', case, 400)
                self.assertTrue(post('confirm', case | {'record': draft['record']})['confirmed'])
                post('analyse', case)
                model.assert_not_called()
        finally:
            post('guest-end', owner)
            post('guest-end', other)

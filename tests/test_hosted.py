from base64 import urlsafe_b64encode
from hashlib import sha256
import io
import json
import re
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlencode, urlsplit
from wsgiref.util import setup_testing_defaults
from zipfile import ZipFile

import core
import hosted
from local_timeline import LocalTimeline
from private_chat_plugin import CLIENT_ID, CODEX_CLIENT_ID, REDIRECT_URI, SCOPE


class HostedDemoTests(unittest.TestCase):
    origin = 'https://case-companion.onrender.com'

    def test_consumer_act_is_public_and_contains_all_sections(self):
        status, headers, body = self.call(hosted.create_app(self.origin), '/api/legal/consumer-protection-act')
        self.assertEqual(status, 200)
        self.assertIn('application/json', headers['Content-Type'])
        act = json.loads(body)
        sections = act['sections']
        self.assertEqual([section['number'] for section in sections], list(range(1, 108)))
        self.assertTrue(all(section['heading'] and section['text'] and 1 <= section['page'] <= 40
                            for section in sections))
        self.assertIn('two years', sections[68]['text'])
        self.assertIn('General Clauses Act, 1897', sections[-1]['text'])

    def test_food_safety_act_includes_schedules_and_verified_amendments(self):
        status, headers, body = self.call(hosted.create_app(self.origin), '/api/legal/food-safety-and-standards-act')
        self.assertEqual(status, 200)
        self.assertIn('application/json', headers['Content-Type'])
        act = json.loads(body)
        sections = act['sections']
        self.assertEqual([section['number'] for section in sections], list(range(1, 102)))
        self.assertTrue(all(section['heading'] and section['text'] and 1 <= section['page'] <= 66
                            for section in sections))
        first, second = act['schedules']
        self.assertEqual((first['heading'], second['heading']), ('First Schedule', 'Second Schedule'))
        self.assertIn('Pondicherry', first['text'])
        self.assertIn('The Prevention of Food Adulteration Act, 1954', second['text'])
        self.assertIn('Essential Commodities', second['text'])
        self.assertIn('extend to three months and also with fine which may extend to three lakh', sections[58]['text'])
        for number in (61, 63):
            self.assertTrue(sections[number - 1]['heading'].startswith('Penalty'))
            self.assertIn('liable to penalty which may extend to ten lakh rupees', sections[number - 1]['text'])
        for number in (59, 61, 63):
            self.assertEqual(sections[number - 1]['amendment']['effective_from'], '8 November 2023')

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

    def test_mcp_only_disables_provider_even_with_existing_settings(self):
        with patch.dict('os.environ', {'CASE_COMPANION_MCP_ONLY': '1', 'CASE_COMPANION_LIVE_AI': '1'}), \
                patch('core.configured', return_value=True):
            self.assertFalse(object.__new__(hosted.HostedRequest).live_enabled())

    def test_hosted_live_ai_has_no_guest_call_cap(self):
        request = object.__new__(hosted.HostedRequest)
        self.assertIsNone(request.reserve_live_calls('expired-or-new-guest', 10_000))

    def call(self, app, path, payload=None, *, host='case-companion.onrender.com', origin=None,
             headers=None, form=False):
        environ = {}
        setup_testing_defaults(environ)
        url = urlsplit(path)
        environ.update(PATH_INFO=url.path, QUERY_STRING=url.query, HTTP_HOST=host)
        for key, value in (headers or {}).items():
            environ['HTTP_' + key.upper().replace('-', '_')] = value
        if origin:
            environ['HTTP_ORIGIN'] = origin
        if payload is not None:
            body = (urlencode(payload) if form else json.dumps(payload)).encode()
            environ.update(REQUEST_METHOD='POST', CONTENT_LENGTH=str(len(body)),
                           CONTENT_TYPE='application/x-www-form-urlencoded' if form else 'application/json')
            environ['wsgi.input'] = io.BytesIO(body)
        response = []
        body = b''.join(app(environ, lambda status, headers: response.extend((status, dict(headers)))))
        return int(response[0].split()[0]), response[1], body

    def test_private_plugin_round_trip_without_manual_code_or_model_api(self):
        key = 'test-only-' + 'x' * 40
        resource = self.origin + '/mcp'
        with patch.dict('os.environ', {'CASE_COMPANION_PLUGIN_KEY': key}, clear=True):
            app = hosted.create_app(self.origin)
        self.assertTrue(json.loads(self.call(app, '/api/config')[2])['chat_plugin'])
        self.assertEqual(self.call(app, '/mcp')[0], 405)
        self.assertEqual(json.loads(self.call(app, '/.well-known/oauth-protected-resource/mcp')[2])['resource'], resource)
        verifier = 'v' * 43
        challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip('=')
        identity = {'client_id': CLIENT_ID, 'redirect_uri': REDIRECT_URI, 'resource': resource}
        query = identity | {'response_type': 'code', 'scope': SCOPE, 'state': 'test-state',
                            'code_challenge_method': 'S256', 'code_challenge': challenge}
        status, headers, body = self.call(app, '/oauth/authorize?' + urlencode(query))
        self.assertEqual(status, 200)
        self.assertIn(REDIRECT_URI, headers['Content-Security-Policy'])
        form = {'form': re.search(rb'name="form" value="([^"]+)"', body)[1].decode(), 'key': key}
        self.assertEqual(self.call(app, '/oauth/authorize', form, form=True)[0], 403)
        status, headers, _ = self.call(app, '/oauth/authorize', form, form=True, origin=self.origin)
        self.assertEqual(status, 303)
        location = urlsplit(headers['Location'])
        self.assertEqual(location._replace(query='').geturl(), REDIRECT_URI)
        callback = parse_qs(location.query)
        self.assertEqual(callback['state'], ['test-state'])
        self.assertEqual(callback['iss'], [self.origin])
        self.assertIn('; Secure; HttpOnly; SameSite=Strict', headers['Set-Cookie'])
        browser = {'Cookie': headers['Set-Cookie'].split(';')[0]}
        self.assertFalse(json.loads(self.call(app, '/api/config')[2])['browser_linked'])
        self.assertTrue(json.loads(self.call(app, '/api/config', headers=browser)[2])['browser_linked'])
        exchange = identity | {'grant_type': 'authorization_code', 'code': callback['code'][0],
                               'code_verifier': verifier}
        self.assertEqual(self.call(app, '/oauth/token', exchange | {'code_verifier': 'a' * 43}, form=True)[0], 400)
        status, _, token = self.call(app, '/oauth/token', exchange, form=True)
        self.assertEqual(status, 200)
        self.assertEqual(self.call(app, '/oauth/token', exchange, form=True)[0], 400)
        chat = {'Authorization': 'Bearer ' + json.loads(token)['access_token']}

        def rpc(method, params, *, headers=chat, expected=200):
            status, response_headers, response = self.call(app, '/mcp', {
                'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params,
            }, headers=headers)
            self.assertEqual(status, expected, response)
            if expected == 401:
                self.assertIn('resource_metadata', response_headers['WWW-Authenticate'])
                return None
            return json.loads(response)['result']

        def post(path, payload, *, headers=browser, expected=200):
            status, response_headers, response = self.call(app, '/api/' + path, payload, origin=self.origin,
                                                           headers=headers)
            self.assertEqual(status, expected, response)
            self.assertEqual(response_headers['Cache-Control'], 'no-store')
            return json.loads(response)

        rpc('initialize', {}, headers={}, expected=401)
        tools = rpc('tools/list', {})['tools']
        self.assertEqual([tool['name'] for tool in tools], ['read_shared_case', 'submit_timeline_draft'])
        init = rpc('initialize', {'protocolVersion': '2025-11-25'})
        self.assertEqual(init['protocolVersion'], '2025-11-25')
        self.assertIn('Group related steps', init['instructions'])
        self.assertIn('timing or delay is disputed', init['instructions'])
        read = {'name': 'read_shared_case'}
        rpc('tools/call', read, headers={}, expected=401)
        self.assertTrue(rpc('tools/call', read)['isError'])
        owner = {'guest': post('guest', {})['guest']}
        other = {'guest': post('guest', {})['guest']}
        self.addCleanup(post, 'guest-end', owner)
        self.addCleanup(post, 'guest-end', other)
        story = '  On 8 March 2026, the fictional kettle stopped working.\n' + ' ' * 8000 + '\nI bought it on 6 March 2026.  '
        with patch('core.model_json') as model:
            post('chat-handoff/plugin-share', owner | {'story': story}, headers={}, expected=403)
            self.assertEqual(post('chat-handoff/plugin-share', owner | {'story': story}),
                             {'status': 'pending', 'expires_in': 600})
            post('chat-handoff/plugin-share', other | {'story': 'Different case.'}, expected=409)
            case = json.loads(rpc('tools/call', read)['content'][0]['text'])
            self.assertEqual(case['case_input']['story'], story)
            self.assertIn('related steps', case['record_format']['events'][0]['description'])
            post('chat-handoff/read', owner | {'code': case['case_ref']}, expected=404)
            self.assertEqual(post('chat-handoff/plugin-status', owner)['status'], 'pending')
            # Simulate the MCP client's answer independently of website extraction.
            record = {
                'summary': 'The kettle stopped working two days after purchase.',
                'next_step': 'Check the order receipt for the seller name so you can identify who supplied the kettle.',
                'location': 'Unknown', 'goal': 'Please confirm the remedy you want.',
                'events': [
                    {'date': '2026-03-06', 'description': 'I bought the kettle.', 'basis': 'Reported account'},
                    {'date': '2026-03-08', 'description': 'The kettle stopped working.', 'basis': 'Reported account'},
                ],
                'questions': ['Do you have the receipt?'], 'contradictions': [], 'evidence': [],
            }
            submit = {'name': 'submit_timeline_draft', 'arguments': {'case_ref': case['case_ref'], 'record': record}}
            record['events'][0]['basis'] = '[D9 p.1]'
            self.assertTrue(rpc('tools/call', submit)['isError'])
            record['events'][0]['basis'] = 'Reported account'
            self.assertEqual(json.loads(rpc('tools/call', submit)['content'][0]['text'])['status'], 'ready')
            self.assertTrue(rpc('tools/call', submit)['isError'])
            self.assertEqual(post('chat-handoff/plugin-status', owner)['status'], 'ready')
            post('chat-handoff/receive', other, expected=404)
            post('chat-handoff/receive', owner, headers={}, expected=403)
            draft = post('chat-handoff/receive', owner)
            self.assertEqual(draft['record']['next_step'], record['next_step'])
            updated = core.offline_intake('I found the receipt.', '', draft['record'])
            self.assertNotIn('next_step', updated)
            self.assertEqual([event['date'] for event in draft['record']['events']], ['2026-03-06', '2026-03-08'])
            self.assertEqual(post('chat-handoff/plugin-status', owner)['status'], 'closed')
            received = owner | {'id': draft['id']}
            post('analyse', received, expected=400)
            self.assertTrue(post('confirm', received | {'record': draft['record']})['confirmed'])
            post('analyse', received)
            model.assert_not_called()

    def test_codex_oauth_requires_registered_loopback_and_binds_code_to_exact_redirect(self):
        key = 'test-only-' + 'x' * 40
        with patch.dict('os.environ', {'CASE_COMPANION_PLUGIN_KEY': key}, clear=True):
            app = hosted.create_app(self.origin)
        verifier = 'v' * 43
        challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip('=')
        redirect_uri = 'http://127.0.0.1:49152/callback'
        identity = {'client_id': CODEX_CLIENT_ID, 'redirect_uri': redirect_uri, 'resource': self.origin + '/mcp'}
        query = identity | {'response_type': 'code', 'scope': SCOPE, 'state': 'codex-test',
                            'code_challenge_method': 'S256', 'code_challenge': challenge}
        authorize = '/oauth/authorize?'
        for callback in (REDIRECT_URI, 'http://127.0.0.1:65536/callback', 'http://127.0.0.1/callback',
                         'http://127.0.0.1:49152/callback?x=1', 'http://127.0.0.1:49152/callback#x',
                         'http://127.0.0.1:49152/callback/other', 'http://example.test:49152/callback',
                         'http://user@127.0.0.1:49152/callback'):
            with self.subTest(callback=callback):
                self.assertEqual(self.call(app, authorize + urlencode(query | {'redirect_uri': callback}))[0], 400)
        for invalid in ({'client_id': CLIENT_ID}, {'code_challenge_method': 'plain'}, {'resource': self.origin}):
            self.assertEqual(self.call(app, authorize + urlencode(query | invalid))[0], 400)
        localhost = query | {'redirect_uri': 'http://localhost:49153/callback'}
        self.assertEqual(self.call(app, authorize + urlencode(localhost))[0], 200)

        status, headers, body = self.call(app, authorize + urlencode(query))
        self.assertEqual(status, 200)
        self.assertTrue(headers['Content-Security-Policy'].endswith("form-action 'self' " + redirect_uri))
        form = {'form': re.search(rb'name="form" value="([^"]+)"', body)[1].decode(), 'key': key}
        status, headers, _ = self.call(app, '/oauth/authorize', form, form=True, origin=self.origin)
        self.assertEqual(status, 303)
        location = urlsplit(headers['Location'])
        self.assertEqual(location._replace(query='').geturl(), redirect_uri)
        callback = parse_qs(location.query)
        self.assertEqual(callback['state'], ['codex-test'])
        self.assertEqual(callback['iss'], [self.origin])
        exchange = identity | {'grant_type': 'authorization_code', 'code': callback['code'][0],
                               'code_verifier': verifier}
        for invalid in ({'client_id': CLIENT_ID, 'redirect_uri': REDIRECT_URI},
                        {'redirect_uri': 'http://127.0.0.1:49153/callback'},
                        {'code_verifier': 'a' * 43}, {'resource': self.origin}):
            self.assertEqual(self.call(app, '/oauth/token', exchange | invalid, form=True)[0], 400)
        status, _, token = self.call(app, '/oauth/token', exchange, form=True)
        self.assertEqual(status, 200)
        self.assertEqual(self.call(app, '/oauth/token', exchange, form=True)[0], 400)
        chat = {'Authorization': 'Bearer ' + json.loads(token)['access_token']}
        status, _, result = self.call(app, '/mcp', {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, headers=chat)
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(result)['result']['tools']), 2)

    def test_guest_timeline_uses_self_hosted_model_and_falls_back_without_remote_calls(self):
        timeline = LocalTimeline()
        timeline.process = Mock()
        timeline.process.poll.return_value = None
        story = 'The shop refunded me. I asked for a refund. First I bought the kettle.'
        original = core.offline_intake(story, '')
        with patch.dict('os.environ', {'CASE_COMPANION_LIVE_AI': '1', 'LAWYER_API_KEY': 'test-key',
                                       'LAWYER_API_BASE': 'https://example.test/v1', 'LAWYER_MODEL': 'test-model'}, clear=True):
            app = hosted.create_app(self.origin, timeline)
            config = json.loads(self.call(app, '/api/config')[2])
            self.assertTrue(config['timeline_ai'])
            self.assertFalse(config['live'])
            guest = {'guest': json.loads(self.call(app, '/api/guest', {}, origin=self.origin)[2])['guest']}
            self.addCleanup(self.call, app, '/api/guest-end', guest, origin=self.origin)
            for model_order, expected_mode, expected_order in (
                    ([2, 3, 1], 'Self-hosted AI timeline', [2, 1, 0]),
                    ([2, 2, 1], 'Offline extraction', [0, 1, 2])):
                with self.subTest(model_order=model_order):
                    response = {'choices': [{'finish_reason': 'stop', 'message': {
                        'content': json.dumps({'order': model_order}),
                    }}]}
                    with patch.object(timeline.http, 'open', return_value=io.BytesIO(json.dumps(response).encode())) as local, \
                            patch('core.model_json') as remote:
                        status, _, raw = self.call(app, '/api/intake', guest | {'story': story, 'live_consent': True},
                                                   origin=self.origin)
                        self.assertEqual(status, 200, raw)
                        request = local.call_args.args[0]
                        self.assertEqual(request.full_url, 'http://127.0.0.1:8791/v1/chat/completions')
                        self.assertIsNone(request.get_header('Authorization'))
                        self.assertFalse(json.loads(request.data)['cache_prompt'])
                        remote.assert_not_called()
                    draft = json.loads(raw)
                    self.assertEqual(draft['mode'], expected_mode)
                    self.assertEqual(draft['record']['events'], [original['events'][i] for i in expected_order])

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
                question = {**payload, 'question': 'Can I get a refund or replacement?'}
                self.assertEqual(self.call(app, '/api/legal-question', question, origin=self.origin)[0], 400)
                post('confirm', {**payload, 'record': intake['record']})
                grounded = json.loads(post('legal-question', question))
                self.assertEqual([source['id'] for source in grounded['sources']], ['cpa-39'])
                post('analyse', {**payload, 'live_consent': True})
                post('draft', {**payload, 'options': {'kind': 'Consumer commission complaint'}})
                with ZipFile(io.BytesIO(post('export', payload))) as docx:
                    self.assertIn(b'CONSUMER COMPLAINT', docx.read('word/document.xml'))
                model.assert_not_called()
            finally:
                post('guest-end', {'guest': guest})

    def test_manual_handoff_is_unavailable(self):
        app = hosted.create_app(self.origin)
        self.assertNotIn('chat_handoff', json.loads(self.call(app, '/api/config')[2]))
        self.assertNotIn(b'Create handoff code', self.call(app, '/')[2])

        status, _, body = self.call(app, '/api/guest', {}, origin=self.origin)
        self.assertEqual(status, 200)
        guest = {'guest': json.loads(body)['guest']}
        self.addCleanup(self.call, app, '/api/guest-end', guest, origin=self.origin)
        for action in ('start', 'read', 'submit'):
            with self.subTest(action=action):
                payload = guest | {'story': 'A fictional story.', 'code': 'x' * 32}
                status, _, _ = self.call(app, '/api/chat-handoff/' + action, payload, origin=self.origin)
                self.assertEqual(status, 404)

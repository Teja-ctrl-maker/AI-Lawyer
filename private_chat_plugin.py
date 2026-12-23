"""Private, single-operator ChatGPT connection for shared case drafts."""
import base64
from collections import deque
from dataclasses import dataclass
import hashlib
from http.cookies import CookieError, SimpleCookie
import json
import os
import re
import secrets
import threading
import time
from urllib.parse import urlencode

from chat_handoff import INSTRUCTIONS, RECORD_FORMAT


CLIENT_ID = 'https://chatgpt.com/oauth/client.json'
REDIRECT_URI = 'https://chatgpt.com/connector_platform_oauth_redirect'
CODEX_CLIENT_ID = 'https://chatgpt.com/oauth/codex/client.json'
CODEX_CALLBACK = re.compile(r'http://(?:127\.0\.0\.1|localhost):([1-9][0-9]{0,4})/callback')
SCOPE = 'case:handoff'
COOKIE = '__Host-case-companion-plugin'
SESSION_SECONDS = 7 * 24 * 60 * 60
VERSIONS = ('2025-11-25', '2025-06-18', '2025-03-26')
TOKEN = re.compile(r'[A-Za-z0-9_-]{43}')
PKCE = re.compile(r'[A-Za-z0-9._~-]{43,128}')
STRINGS = {'type': 'array', 'items': {'type': 'string'}}
EVENT = {
    'type': 'object',
    'properties': {'date': {'type': ['string', 'null']},
                   **{key: {'type': 'string'} for key in ('day', 'time', 'description', 'basis')}},
    'required': ['date', 'description', 'basis'], 'additionalProperties': False,
}
RECORD = {
    'type': 'object',
    'properties': {**{key: {'type': 'string'} for key in ('summary', 'goal', 'location')},
                   'next_step': {'type': 'string', 'maxLength': 600, 'description': RECORD_FORMAT['next_step']},
                   **{key: STRINGS for key in ('evidence', 'questions', 'contradictions')},
                   'events': {'type': 'array', 'items': EVENT}},
    'required': [key for key in RECORD_FORMAT if key != 'next_step'], 'additionalProperties': False,
}
TOOLS = [
    {'name': 'read_shared_case', 'title': 'Read shared Case Companion story',
     'description': 'Read the complete story and selected evidence for the case the user shared from Case Companion.',
     'inputSchema': {'type': 'object', 'properties': {}, 'additionalProperties': False},
     'annotations': {'readOnlyHint': True, 'openWorldHint': False}},
    {'name': 'submit_timeline_draft', 'title': 'Return draft timeline to Case Companion',
     'description': 'After reading a shared case, return an unconfirmed timeline. The user reviews it on the website.',
     'inputSchema': {'type': 'object',
                     'properties': {'case_ref': {'type': 'string'}, 'record': RECORD},
                     'required': ['case_ref', 'record'], 'additionalProperties': False},
     'annotations': {'readOnlyHint': False, 'destructiveHint': False, 'openWorldHint': False}},
]
for tool in TOOLS:
    tool['securitySchemes'] = [{'type': 'oauth2', 'scopes': [SCOPE]}]
    tool['_meta'] = {'securitySchemes': tool['securitySchemes']}


@dataclass
class Link:
    owner: str
    deadline: float


class PrivateChatPlugin:
    """One linked browser and ChatGPT client per authorization, kept in memory."""

    @classmethod
    def configured(cls, origin):
        key = os.getenv('CASE_COMPANION_PLUGIN_KEY', '')
        if origin.startswith('https://') and re.fullmatch(r'[A-Za-z0-9_-]{32,128}', key):
            return cls(origin, key)
        return None

    def __init__(self, origin, key):
        self.origin = origin
        self.resource = origin + '/mcp'
        self.key = key
        self.lock = threading.RLock()
        self.forms = {}
        self.codes = {}
        self.browsers = {}
        self.access_tokens = {}
        self.failed_links = deque()

    def prune(self):
        now = time.monotonic()
        for entries in (self.forms, self.codes, self.browsers, self.access_tokens):
            for token in [token for token, entry in entries.items() if entry.deadline <= now]:
                del entries[token]
        while self.failed_links and now - self.failed_links[0] >= 60:
            self.failed_links.popleft()

    def owner(self, token, entries):
        if not TOKEN.fullmatch(token):
            return None
        with self.lock:
            self.prune()
            entry = entries.get(token)
            return entry.owner if entry else None

    def browser_owner(self, headers):
        try:
            cookies = SimpleCookie(headers.get('Cookie', ''))
        except CookieError:
            return None
        value = cookies.get(COOKIE)
        return self.owner(value.value, self.browsers) if value else None

    def authorized_owner(self, headers):
        scheme, _, token = headers.get('Authorization', '').partition(' ')
        return self.owner(token, self.access_tokens) if scheme.lower() == 'bearer' else None

    def resource_metadata(self):
        return {'resource': self.resource, 'authorization_servers': [self.origin],
                'scopes_supported': [SCOPE], 'bearer_methods_supported': ['header']}

    def oauth_metadata(self):
        return {'issuer': self.origin, 'authorization_endpoint': self.origin + '/oauth/authorize',
                'token_endpoint': self.origin + '/oauth/token', 'scopes_supported': [SCOPE],
                'response_types_supported': ['code'], 'grant_types_supported': ['authorization_code'],
                'code_challenge_methods_supported': ['S256'], 'token_endpoint_auth_methods_supported': ['none'],
                'authorization_response_iss_parameter_supported': True,
                'client_id_metadata_document_supported': True}

    def authorize_form(self, fields):
        client_id = fields.get('client_id', '')
        redirect_uri = fields.get('redirect_uri', '')
        loopback = CODEX_CALLBACK.fullmatch(redirect_uri) if client_id == CODEX_CLIENT_ID else None
        known_client = (client_id, redirect_uri) == (CLIENT_ID, REDIRECT_URI)
        if (not (known_client or (loopback and int(loopback[1]) <= 65535))
                or fields.get('resource') != self.resource or fields.get('response_type') != 'code'
                or fields.get('scope', SCOPE) != SCOPE or fields.get('code_challenge_method') != 'S256'
                or not TOKEN.fullmatch(fields.get('code_challenge', ''))
                or not 1 <= len(fields.get('state', '')) <= 512):
            raise ValueError('Invalid ChatGPT authorization request.')
        form = secrets.token_urlsafe(32)
        with self.lock:
            self.prune()
            if len(self.forms) >= 128:
                raise ValueError('Too many pending connections. Try again shortly.')
            self.forms[form] = OAuthForm(fields['state'], fields['code_challenge'], time.monotonic() + 300,
                                         client_id, redirect_uri)
        html = ('<!doctype html><html lang="en"><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                '<title>Link Case Companion to ChatGPT</title><h1>Link Case Companion to ChatGPT</h1>'
                '<p>ChatGPT can read a case you share and return an unconfirmed timeline.</p>'
                '<form action="/oauth/authorize" method="post">'
                f'<input type="hidden" name="form" value="{form}">'
                '<label>Private linking key <input name="key" type="password" required '
                'maxlength="128" autocomplete="off"></label> '
                '<button>Link this browser and ChatGPT</button></form></html>').encode()
        return html, redirect_uri

    def approve(self, fields):
        with self.lock:
            self.prune()
            form = self.forms.get(fields.get('form', ''))
            if form is None:
                raise ValueError('This connection request expired. Start again in ChatGPT.')
            if len(self.failed_links) >= 12:
                return None
            submitted = fields.get('key', '')
            if not submitted.isascii() or not secrets.compare_digest(submitted, self.key):
                self.failed_links.append(time.monotonic())
                return None
            del self.forms[fields['form']]
            if len(self.browsers) >= 16:
                raise ValueError('Too many linked browsers. Restart the service to clear old connections.')
            owner, browser, code = (secrets.token_urlsafe(32) for _ in range(3))
            now = time.monotonic()
            self.codes[code] = OAuthCode(owner, form.challenge, now + 120, form.client_id, form.redirect_uri)
            self.browsers[browser] = Link(owner, now + SESSION_SECONDS)
        location = form.redirect_uri + '?' + urlencode({'code': code, 'state': form.state, 'iss': self.origin})
        cookie = f'{COOKIE}={browser}; Max-Age={SESSION_SECONDS}; Path=/; Secure; HttpOnly; SameSite=Strict'
        return location, cookie

    def exchange(self, fields):
        verifier = fields.get('code_verifier', '')
        if (fields.get('resource') != self.resource or fields.get('grant_type') != 'authorization_code'
                or not PKCE.fullmatch(verifier)):
            return None
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode('ascii')).digest()).decode().rstrip('=')
        with self.lock:
            self.prune()
            code = fields.get('code', '')
            pending = self.codes.get(code)
            if (not pending or fields.get('client_id') != pending.client_id
                    or fields.get('redirect_uri') != pending.redirect_uri
                    or not secrets.compare_digest(challenge, pending.challenge)):
                return None
            del self.codes[code]
            token = secrets.token_urlsafe(32)
            self.access_tokens[token] = Link(pending.owner, time.monotonic() + SESSION_SECONDS)
        return {'access_token': token, 'token_type': 'Bearer', 'expires_in': SESSION_SECONDS, 'scope': SCOPE}

    def challenge(self):
        return {'WWW-Authenticate': f'Bearer resource_metadata="{self.origin}/.well-known/oauth-protected-resource/mcp", scope="{SCOPE}"'}


@dataclass
class OAuthForm:
    state: str
    challenge: str
    deadline: float
    client_id: str
    redirect_uri: str


@dataclass
class OAuthCode:
    owner: str
    challenge: str
    deadline: float
    client_id: str
    redirect_uri: str


def mcp_reply(message, call):
    if not isinstance(message, dict) or message.get('jsonrpc') != '2.0' or not isinstance(message.get('method'), str):
        return {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32600, 'message': 'Invalid request'}}
    method = message['method']
    if 'id' not in message:
        return None
    request_id = message['id']
    if type(request_id) not in (str, int):
        return {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32600, 'message': 'Invalid request ID'}}
    reply = {'jsonrpc': '2.0', 'id': request_id}
    params = message.get('params', {})
    if not isinstance(params, dict):
        return reply | {'error': {'code': -32602, 'message': 'Invalid params'}}
    if method == 'initialize':
        version = params.get('protocolVersion')
        result = {'protocolVersion': version if version in VERSIONS else VERSIONS[0],
                  'serverInfo': {'name': 'case-companion', 'version': '1.0'}, 'capabilities': {'tools': {}},
                  'instructions': 'Read only a case the user explicitly shared. ' + INSTRUCTIONS +
                  ' Return the draft using submit_timeline_draft and its case_ref.'}
    elif method == 'ping':
        result = {}
    elif method == 'tools/list':
        result = {'tools': TOOLS}
    elif method == 'tools/call':
        try:
            response = call(params.get('name'), params.get('arguments', {}))
        except (ValueError, TypeError, AttributeError):
            result = {'isError': True, 'content': [{'type': 'text', 'text':
                      'Case unavailable or draft invalid. Read the shared case again and check the draft format.'}]}
        else:
            result = {'content': [{'type': 'text', 'text': json.dumps(response, ensure_ascii=False)}]}
    else:
        return reply | {'error': {'code': -32601, 'message': 'Unknown method'}}
    return reply | {'result': result}

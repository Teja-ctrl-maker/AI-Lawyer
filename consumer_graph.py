"""Consumer Act paragraph search and bounded traversal of statutory relationships."""
from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path
import re
import sqlite3
from threading import Lock

from research import has_phrase

CHAPTERS = ((2, 'I'), (9, 'II'), (27, 'III'), (73, 'IV'), (81, 'V'),
            (87, 'VI'), (93, 'VII'), (107, 'VIII'))
# Editorial links supplement references printed in the Act.
LINKS = {
    '2(22)': [('Scope', '82'), ('Claim', '83')],
    '2(11)': [('Service definition', '2(42)')],
    '10': [('Appointment rules', '11')],
    '2(46)': [('State Commission procedure', '49'), ('National Commission procedure', '59')],
    '21': [('Definition', '2(28)'), ('Appeal', '24')],
    '35': [('Who qualifies', '2(7)'), ('Filing period', '69'), ('Admission', '36')],
    '38': [('Findings and remedies', '39'), ('Definition of defect', '2(10)')],
    '39': [('Defect', '2(10)'), ('Deficiency', '2(11)'), ('Procedure', '38')],
    '41': [('Mediation exception', '81'), ('Settlement', '80')],
    '49': [('Filing', '35'), ('Procedure', '38'), ('Remedies', '39')],
    '59': [('Filing', '35'), ('Procedure', '38'), ('Remedies', '39')],
    '71': [('Non-compliance', '72')], '72': [('Appeal against penalty', '73')],
    '83': [('Harm', '2(22)'), ('Scope', '82'), ('Exceptions', '87')],
    '84': [('Exceptions', '87'), ('Harm', '2(22)'), ('Scope', '82')],
    '85': [('Harm', '2(22)'), ('Scope', '82')],
    '86': [('Exceptions', '87'), ('Harm', '2(22)'), ('Scope', '82')],
    '87': [('Seller liability', '86'), ('Manufacturer liability', '84')],
}
# These references in the Gazette refer to other enactments.
EXTERNAL = {(2, 3), (38, 193), (38, 228), (38, 195), (56, 177), (90, 320), (95, 21), (107, 6)}
REFERENCE = re.compile(r'(?<![-\w])sections?\s+(\d+(?:(?:,\s*|\s+and\s+)\d+)*)', re.I)
REQUEST = re.compile(r'(?<!\w)(?:sections?\s+|§\s*)(\d+[a-z]?(?:\s*\([a-z0-9]+\))*)', re.I)
IGNORE = set('the and for what does about that are how can consumer protection act under with section this case which from have would could should explain please apply there get'.split())


def paragraphs(section):
    """Keep original paragraph boundaries, recording parent labels without rewriting text."""
    number = str(section['number'])
    stack = []
    for raw in section['text'].split('\n\n'):
        body = raw.removeprefix(number + '. ')
        label = re.match(r'^\(([a-zA-Z0-9]+)\)', body)
        if label:
            token = label[1]
            if token.isdigit():
                stack = []
            elif token in ('a', 'A', 'I', 'i') and not (token == 'i' and 'h' in stack):
                if token == 'a' and number == '2' and stack[:1] == ['7']:
                    stack = ['7']
            else:
                # Find the previous sibling even after intervening nested lists.
                for depth in reversed(range(len(stack))):
                    previous = stack[depth]
                    if previous.isdigit():
                        break
                    if (token in ('ii','iii','iv','v','vi','vii','viii','ix','x','II','III')
                            and previous in ('i','ii','iii','iv','v','vi','vii','viii','ix','I','II')):
                        stack = stack[:depth]
                        break
                    if len(previous) == len(token) and previous[:-1] == token[:-1] and ord(previous[-1])+1 == ord(token[-1]):
                        stack = stack[:depth]
                        break
                    if token == 'za' and previous == 'z':
                        stack = stack[:depth]
                        break
            stack.append(token)
        yield number + ''.join(f'({part})' for part in stack), raw


class ConsumerGraph:
    def __init__(self):
        self.act = json.loads((Path(__file__).parent / 'data/consumer_act.json').read_text(encoding='utf-8'))
        self.sections = {}
        self.nodes = {}
        self.edges = defaultdict(list)
        self.lock = Lock()
        self.db = sqlite3.connect(':memory:', check_same_thread=False)
        self.db.execute("CREATE VIRTUAL TABLE chunks USING fts5(path UNINDEXED, heading, paragraph, tokenize='porter unicode61')")
        for section in self.act['sections']:
            n = section['number']
            root = str(n)
            self.sections[root] = section
            self.nodes[root] = section['text']
            parts = list(paragraphs(section))
            for i, (path, raw) in enumerate(parts):
                if path != root and path not in self.nodes:
                    end = i + 1
                    while end < len(parts) and (parts[end][0] == path or parts[end][0].startswith(path + '(')):
                        end += 1
                    self.nodes[path] = '\n\n'.join(text for _, text in parts[i:end])
                self.db.execute('INSERT INTO chunks VALUES(?,?,?)', (path, section['heading'], raw))
                for match in REFERENCE.finditer(raw):
                    for value in re.findall(r'\d+', match[1]):
                        if (n, int(value)) not in EXTERNAL and 1 <= int(value) <= 107 and value != root:
                            self.edges[path].append(('Statutory reference', value))
        self.db.commit()
        self.definitions = {}
        for number in range(1, 48):
            path = f'2({number})'
            term = re.search(r'"([^"]+)"', self.nodes[path])
            if term:
                self.definitions[term[1].lower()] = path
        for path, links in LINKS.items():
            self.edges[path] = links + self.edges[path]
        if set(self.sections) != {str(i) for i in range(1,108)}:
            raise ValueError('Incomplete consumer statute index')
        if any(target not in self.nodes for links in self.edges.values() for _, target in links):
            raise ValueError('Unknown consumer statute reference')

    def search(self, query):
        words = sorted(set(re.findall(r'[a-z]{3,}', query)) - IGNORE)[:28]
        if not words:
            return None
        with self.lock:
            rows = self.db.execute(
                'SELECT path, heading, paragraph FROM chunks WHERE chunks MATCH ? ORDER BY bm25(chunks,0,3,1) LIMIT 12',
                (' OR '.join(words),)).fetchall()
        for path, heading, text in rows:
            hits = set(words) & set(re.findall(r'[a-z]+', (heading+' '+text).lower()))
            if len(hits) >= 2 or (len(words) == 1 and hits and words[0] in heading.lower()):
                return path
        return None

    def expand(self, paths):
        queue = [('Direct match', path) for path in paths]
        seen = set()
        sources = []
        while queue and len(sources) < 5:
            relation, path = queue.pop(0)
            if path in seen:
                continue
            seen.add(path)
            root = path.split('(')[0]
            section = self.sections[root]
            chapter = next(name for end, name in CHAPTERS if int(root) <= end)
            # Supply the complete parent, including any trailing exceptions. Definitions
            # have their own boundaries and share the introductory words of section 2.
            context = section['text']
            if root == '2' and path != root:
                parent = path.split(')')[0] + ')'
                context = context.split('\n\n')[0] + '\n\n' + self.nodes[parent]
            sources.append(dict(id='cpa-' + path.replace('(', '-').replace(')', ''),
                                title=self.act['title'], section='Section '+path, heading=section['heading'],
                                url=f"{self.act['source']}#page={section['page']}", edition=self.act['edition'],
                                quote=context, focus=self.nodes[path] if path != root else '',
                                relation=relation, chapter=chapter, amendment=None))
            if relation == 'Direct match' or root == '72':
                queue.extend(self.edges.get(path, []))
                if path != root and root != '2':
                    queue.extend(self.edges.get(root, []))
                elif path == root and root != '2':
                    for child, links in self.edges.items():
                        if child.startswith(root + '('):
                            queue.extend(links)
        return sources


@lru_cache(maxsize=1)
def graph():
    return ConsumerGraph()


def route(query, facts):
    """Prioritise the question. Use case facts to resolve parties and context."""
    def asks(pattern):
        return re.search(pattern, query)

    if asks(r'chief commissioner') and asks(r'appoint'):
        return ['10'], 'The Central Government appoints the Chief Commissioner under Section 10(2). Section 11 covers rules on recruitment and service conditions.'
    if asks(r'defin|meaning|what is|what does.*mean') and not asks('harm|unfair contract'):
        definitions = graph().definitions
        for term in sorted(definitions, key=len, reverse=True):
            if term != 'consumer' and has_phrase(query, term):
                return [definitions[term]], f'Open the definition of “{term}” below to check its scope and any exclusions.'
    if asks(r'appeal') and not asks('state commission order|national commission order') and (asks(r'district|mediat|settlement') or 'district commission' in facts):
        return ['41'], 'Check whether the District Commission recorded a mediated settlement. Section 41 excludes appeals against those settlement orders. For other eligible orders, check the 45-day period, deposit requirement and possible grounds for delay.'
    if asks(r'non.compliance|enforce.*order|ignored.*order|order.*ignored|refus.*obey'):
        return ['71'], 'Enforcement of an order and the penalty for failing to comply are separate steps. Check the order and proof of non-compliance. Section 73 deals with appeals against a Section 72 order.'
    if asks(r'misleading ad\b|misleading advert|false advert|deceptive advert'):
        return ['21'], 'Check the exact advertising claim against the definition. Section 21 covers Central Authority action after investigation. Section 24 concerns an appeal against its order.'
    if asks(r'unfair contract'):
        return ['2(46)'], 'Compare the disputed term with the definition of an unfair contract. Check the State and National Commission provisions on declaring unfair terms void.'
    if asks(r'self.employ|commercial purpose|livelihood|am i a consumer|resale|qualify as a consumer'):
        return ['2(7)'], 'Check the purpose of the purchase. The definition excludes resale and commercial use, with a specific exception for goods bought and used exclusively to earn a livelihood through self-employment.'
    if asks(r'lab(?:oratory)? test|test.*defect|defect.*test'):
        return ['38(2)'], 'When a defect in goods requires analysis or testing, check the sample and laboratory procedure in Section 38(2). The resulting findings matter for remedies under Section 39.'
    if asks(r'defin.*harm|harm mean|what is harm|damage.*product itself|count as harm'):
        return ['2(22)'], 'Check the definition of harm before relying on product liability. Damage to the product itself is excluded from this definition. Other remedies for defective goods may still need consideration.'
    if asks(r'product liability|seller.*liable|manufacturer.*liable|missing warning|failure to warn|failed to warn|seller.*warning|manufacturer.*warning'):
        parties = query if asks('seller|manufacturer') else facts
        paths = []
        if 'seller' in parties:
            paths.append('86')
        if 'manufacturer' in parties:
            paths.append('84')
        if 'service provider' in parties:
            paths.append('85')
        return paths or ['83'], 'Identify who made, serviced or sold the product and what harm it caused. Check each party’s conditions separately. ' + (
            'For the seller, check the role it played and whether the product was misused, altered or modified at the time of harm.'
            if '86' in paths else 'Check the statutory definition of harm and any relevant exceptions before relying on this route.')
    return [], ''


def answer(query, facts, date, *, explicit=False):
    index = graph()
    if date and date < '2020-07-20':
        return None
    paths, explanation = route(query, facts)
    if explicit:
        paths = []
        for match in REQUEST.finditer(query):
            paths.append(re.sub(r'\s+', '', match[1]))
            tail = query[match.end():]
            while part := re.match(r'(?:,\s*|\s+and\s+)(\d{1,3}(?:\([a-z0-9]+\))*)(?!\d)', tail):
                paths.append(part[1])
                tail = tail[part.end():]
        explanation = ''
        if not paths or len(paths) > 5 or any(path not in index.nodes for path in paths):
            return {'answer': 'Check the Act and exact section or clause number. I could not verify that reference.',
                    'sources': [], 'mode': 'Limited coverage'}
    if not paths:
        best = index.search(query)
        if not best:
            return None
        paths = [best]
    if any(path.split('(')[0] in ('34','47','58') for path in paths):
        return None
    sources = index.expand(paths)
    if not explanation:
        explanation = f"The closest provision is {sources[0]['section']} on {sources[0]['heading'].rstrip('.').lower()}. Open the citation to check its conditions and exceptions."
    return {'answer': explanation, 'sources': sources, 'mode': 'Consumer Act graph'}


def review_links(candidates):
    """Related reading for existing consumer cards, kept outside the model's legal claims."""
    links = {}
    for item in candidates:
        if not item['id'].startswith('cpa-'):
            continue
        _, number, *clauses = item['id'].split('-')
        path = number + ''.join(f'({part})' for part in clauses)
        if path in graph().nodes:
            links[item['id']] = graph().expand([path])
    return links

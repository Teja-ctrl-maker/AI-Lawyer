"""Question answering over versioned legal references. All citations come from the index."""
from collections import Counter
from functools import lru_cache
import json
import math
import re

import core
import consumer_graph
from research import has_phrase, normalise


STOP_WORDS = set("""a an and are as at be been but by can could did do does for from had has have how i if in is it
me my of on or our shall should so that the their them there these they this to us was we were what when where
which who why will with would you your under section act law laws india indian case please explain about say
available applicable want need use know tell""".split())
ACTS = {
    'cpa': ('consumer_act.json', ('consumer protection act', 'cpa')),
    'fssa': ('food_safety_act.json', ('food safety and standards act', 'fssa', 'fssai')),
    'bns': (None, ('bharatiya nyaya sanhita', 'bns')),
    'bnss': (None, ('bharatiya nagarik suraksha sanhita', 'bnss')),
    'bsa': (None, ('bharatiya sakshya adhiniyam', 'bsa')),
    'pocso': (None, ('pocso', 'protection of children from sexual offences')),
    'sra': (None, ('specific relief act',)),
}
CONSUMER = ('consumer', 'commission', 'warranty', 'seller', 'bought', 'refund', 'marketplace', 'purchase')
FOOD = ('food', 'meal', 'restaurant', 'ate', 'food poisoning', 'unsafe food', 'food business', 'fssai')
SECTION_REFERENCE = re.compile(r'(?<!\w)(?:sections?\s+|§\s*)(\d+[a-z]?(?:\s*\(\d+\))?)(?!\w)')
HISTORICAL_CPA = '2020-07-20'
FOOD_AMENDMENT = '2023-11-08'
NO_ANSWER = 'I couldn’t find a verified source in this library that answers that question. Try naming the Act, section or specific issue.'

# Review wording stays with specific source IDs. Filters below still determine
# whether the identified version and topic can be shown for this question.
REVIEWED_ANSWERS = (
    ('fssa', ('food test', 'food testing', 'test the food', 'test my food', 'sample analysed',
              'sample tested', 'test a sample', 'food sample', 'send for testing'), ('fssa-40',),
     'Section 40 provides a way for a purchaser to have food analysed by a Food Analyst. It requires the purchaser to tell the food business operator at the time of purchase and to pay the prescribed fee. If you bought it already without giving notice, ask the food safety authority what sampling route is available.'),
    ('fssa', ('compensation', 'medical expenses', 'injury compensation'), ('fssa-65',),
     'Section 65 allows the adjudicating officer or court to direct compensation where the supplied food causes injury or death. Medical records and the timing of symptoms can help assess the link.'),
    ('fssa', ('punishment', 'penalty for unsafe food', 'penalty for food poisoning', 'jail', 'imprisonment'), ('fssa-59',),
     'Section 59 deals with unsafe food. The penalty ranges depend on whether the offence resulted in no injury, a non-grievous injury, a grievous injury or death. Check both the applicable version and what evidence links the food to the reported harm.'),
    ('fssa', ('recall', 'recalled', 'withdraw food', 'withdraw the food'), ('fssa-28',),
     'Section 28 sets out recall duties when a food business operator considers, or has reason to believe, that food it processed, manufactured or distributed fails to comply. It covers withdrawing the food from the market and informing the competent authorities. Check which operator handled the product and what shows the problem.'),
    ('fssa', ('unsafe food', 'food poisoning', 'food safety responsibility', 'business responsible'), ('fssa-26',),
     'Section 26 requires food businesses to meet food safety requirements at the stages within their control. Keep the order or purchase record, packaging and any medical or testing records. A person falling ill after eating is a reason to investigate, and the link to that food still needs evidence.'),
    ('cpa', ('limitation', 'filing deadline', 'time limit', 'how long do i have', 'how long to file', 'too late',
             'time to file', 'last date to file'), ('cpa-69',),
     'Section 69 generally gives two years from the date the cause of action arose to file a consumer complaint. A commission can admit a late complaint if sufficient cause is shown and it records its reasons. Establish when the cause of action arose before working out a deadline.'),
    ('cpa', ('how do i file', 'how to file', 'file a complaint', 'lodge a complaint', 'online complaint',
             'can i file', 'who can file', 'file online', 'filing a complaint'), ('cpa-35',),
     'Section 35 identifies who may file a consumer complaint and permits electronic filing as prescribed. Check which commission has jurisdiction and keep the purchase documents and your communications with the seller.'),
    ('cpa', ('district commission appeal', 'appeal a district commission order',
             'appeal the district commission', 'appeal against the district commission'), ('cpa-41',),
     'Section 41 deals with appeals from a District Commission order to the State Commission. It specifies 45 days from the order date and allows late filing for sufficient cause. An appellant ordered to pay generally needs to deposit half that amount. The section excludes District Commission orders recording a settlement through mediation.'),
    ('cpa', ('refund', 'replacement', 'money back', 'repair or replace'), ('cpa-39',),
     'Section 39 allows the District Commission to order remedies such as fixing a defect, replacement, or refund when it makes the findings the section requires. A receipt and the seller’s response can help show what you paid and what happened. The available remedy depends on the facts and findings.'),
)


def terms(value):
    return set(re.findall(r'[^\W_]{3,}', normalise(value))) - STOP_WORDS


def matches_any(text, phrases):
    return any(has_phrase(text, phrase) for phrase in phrases)


def excerpt(text, question_terms=()):
    """Pick a contiguous excerpt from the indexed text, preserving its wording."""
    match = re.search(r'(?m)^\s*\((?:[2-9]|10)\)\s', text)
    chunks = [text[:match.start()].strip(), text[match.start():].strip()] if match else [text]
    wanted = set(question_terms)
    best = max(chunks, key=lambda chunk: len(terms(chunk) & wanted))
    if len(best) <= 860:
        return best
    # Limit prompt and citation size without clipping mid-word.
    return best[:860].rsplit(maxsplit=1)[0] + ' …'


@lru_cache(maxsize=1)
def source_index():
    data = {}
    catalogue = {source['id']: source for source in core.sources() if source['kind'] == 'statute'}
    for prefix, (filename, _) in ACTS.items():
        if not filename:
            continue
        act = json.loads((core.ROOT / 'data' / filename).read_text(encoding='utf-8'))
        for section in act['sections']:
            n = section['number']
            key = f'{prefix}-{n}'
            amendment = section.get('amendment')
            data[key] = {
                'id': key, 'act': prefix, 'title': act['title'], 'section': f'Section {n}',
                'heading': section['heading'], 'text': section['text'],
                'url': f'{act["source"]}#page={section["page"]}', 'edition': act['edition'],
                'amendment': amendment,
            }
    for key, source in catalogue.items():
        if key not in data:
            data[key] = {
                'id': key, 'act': key.split('-')[0], 'title': source['title'], 'section': source['section'],
                'heading': source.get('issue', source['section']), 'text': source['text'],
                'url': source['url'], 'edition': source.get('version', ''), 'amendment': None,
                'effective_from': source.get('effective_from'),
            }
    headings = {k: terms(item['heading']) for k, item in data.items()}
    bodies = {k: terms(item['text']) for k, item in data.items()}
    frequency = Counter(t for bag in bodies.values() for t in bag)
    weights = {t: math.log1p(len(data) / (1 + count)) for t, count in frequency.items()}
    return data, headings, bodies, weights


def citations(rows, query_terms):
    return [{**{key: row[key] for key in ('id', 'title', 'section', 'heading', 'url', 'edition', 'amendment')},
             'quote': excerpt(row['text'], query_terms)} for row in rows]


def legal_answer(question, record, choose=None):
    question = core.textfield(question, 'legal question', 600).strip()
    if not question:
        raise ValueError('Enter a legal question.')
    query = normalise(question)
    query_terms = terms(query)
    data, headings, bodies, weights = source_index()

    def result(answer, rows=(), mode='Limited coverage'):
        sources = citations(rows, query_terms)
        for source in sources:
            if source['id'].startswith('cpa-'):
                root = source['id'].split('-')[1]
                source['quote'] = data['cpa-' + root]['text']
        return {'answer': answer, 'sources': sources, 'mode': mode}

    if core.unresolved_foreign_forum(record):
        return result('The account raises a question about which country’s law or court applies. Resolve that before relying on Indian provisions for this case.')
    if matches_any(query, ('chances of winning', 'will i win', 'win my case', 'win the case', 'probability of winning', 'guarantee')):
        return result('The library cannot predict an outcome. Ask about a specific legal requirement, remedy or type of evidence.')
    if matches_any(query, ('indian penal code', 'ipc', 'code of criminal procedure', 'crpc', '1986 consumer protection act',
                          'consumer protection act 1986', 'e commerce rules', 'constitution', 'gst', 'foreign law',
                          'us law', 'uk law', 'eu law', 'income tax', 'tax refund')) or re.search(r'\barticle\s+\d+', query):
        return result(NO_ANSWER)
    if matches_any(query, ('case law', 'precedent', 'judgment', 'judgments', 'judgement', 'judgements')):
        return result('This search covers statutes. For reviewed court examples connected to your case, see the decisions section in Legal review.')
    if matches_any(query, ('which court', 'which commission', 'pecuniary jurisdiction', 'monetary limit',
                          'jurisdiction limit', 'filing fee', 'how much does it cost to file', 'which forum')):
        return result('The library cannot confirm the forum, monetary limit or filing fee for this case. Check the current rules and the type of complaint before filing.')

    named = {prefix for prefix, (_, aliases) in ACTS.items() if matches_any(query, aliases)}
    refs = {re.sub(r'\s*\((\d+)\)', r'-\1', m[1]) for m in SECTION_REFERENCE.finditer(query)}
    # A named but unsupported Act must never fall through to a same-number section.
    unnamed_act = not named and re.search(r'\bact\b', query) and refs
    if unnamed_act:
        return result('Which Act do you mean? The same section number can refer to different laws.')
    facts = normalise(' '.join(event['description'] for event in record.get('events', [])))[:10000]
    topic = named or {prefix for prefix, hints in (('cpa', CONSUMER), ('fssa', FOOD)) if matches_any(query, hints)}
    if not topic:
        topic = {prefix for prefix, hints in (('cpa', CONSUMER), ('fssa', FOOD)) if matches_any(facts, hints)}

    asked_dates = [date for m in core.DATE_PATTERN.finditer(question) if (date := core.calendar_date(m[0]))]
    dates = asked_dates or [event['date'] for event in record.get('events', []) if event.get('date')]
    date = min(dates) if dates else ''
    if named == {'cpa'} and refs:
        if date and date < HISTORICAL_CPA:
            return result('This date predates the indexed Consumer Protection Act provisions. Check the earlier law.')
        direct = consumer_graph.answer(query, facts, date, explicit=True)
        if direct:
            return direct
    if refs:
        rows = [entry for key, entry in data.items() if
                (not named or entry['act'] in named) and key.split('-', 1)[1] in refs]
        if len(rows) != len(refs):
            return result('I couldn’t find every requested section unambiguously. Include the full Act name and exact section number.')
        return source_answer(rows, date, result, tables=any(x['id'] in ('cpa-34', 'cpa-47', 'cpa-58') for x in rows))
    if 'fssa' in topic and matches_any(query, ('limitation', 'filing deadline', 'time limit', 'how long to file', 'too late')):
        if 'cpa' not in named and not has_phrase(query, 'consumer complaint'):
            return result('Are you asking about a consumer complaint or a food-safety prosecution? They are separate routes with different time limits.')

    consumer_only = topic == {'cpa'} or (not topic and matches_any(query, ('product liability', 'unfair contract')))
    if consumer_only and consumer_graph.route(query, facts)[0] and not (date and date < HISTORICAL_CPA):
        return consumer_graph.answer(query, facts, date)

    for prefix, phrases, ids, answer in REVIEWED_ANSWERS:
        if prefix in topic and matches_any(query, phrases):
            rows = [data[key] for key in ids]
            checked = version_warning(rows, date)
            return result(checked or answer, rows if not checked else (), 'Reviewed answer' if not checked else 'Check the incident date')

    if consumer_only and not (date and date < HISTORICAL_CPA):
        found = consumer_graph.answer(query, facts, date)
        if found:
            return found
    ranked = []
    for key, entry in data.items():
        if (named and entry['act'] not in named) or key in ('cpa-34', 'cpa-47', 'cpa-58'):
            continue
        common = query_terms & bodies[key]
        title_hits = query_terms & headings[key]
        if not (title_hits and common or len(common) >= 3):
            continue
        score = sum(weights.get(t, 1) for t in common) + 2 * sum(weights.get(t, 1) for t in title_hits)
        if entry['act'] in topic:
            score *= 1.2
        ranked.append((score, entry))
    ranked.sort(key=lambda pair: -pair[0])
    if not ranked:
        return result(NO_ANSWER)
    top_score, top = ranked[0]
    # Several heading terms and a clear gap are stronger evidence than reranking
    # with the small model, which can otherwise abstain on a direct title match.
    if (len(ranked) > 1 and len(query_terms & headings[top['id']]) >= 2
            and top_score >= 1.25 * ranked[1][0]):
        return source_answer([top], date, result)
    rows = [row for _, row in ranked[:3]]
    # Model may pick only from the shortlist, or abstain. Source text and citations
    # are always rendered by the server and cannot be changed by the model.
    chosen = choose(question, citations(rows, query_terms)) if choose and len(rows) > 1 else None
    if chosen == 0:
        return result(NO_ANSWER, mode='Self-hosted passage selection')
    if type(chosen) is int and 1 <= chosen <= len(rows):
        return source_answer([rows[chosen - 1]], date, result, mode='Self-hosted passage selection')
    return source_answer(rows[:1], date, result)


def version_warning(rows, date):
    for row in rows:
        if row['amendment'] and (not date or date < FOOD_AMENDMENT):
            return ('The indexed text takes effect from 8 November 2023. An earlier version may apply to this incident.'
                    if date else 'This section changed on 8 November 2023. When did the incident happen? The date determines which version to check.')
        earliest = row.get('effective_from') or (HISTORICAL_CPA if row['act'] == 'cpa' else '')
        if date and earliest and date < earliest:
            return 'The timeline includes a date before this provision’s indexed version took effect. Which event and date does your question refer to? An earlier law or version may apply.'
    return ''


def source_answer(rows, date, result, *, tables=False, mode='Retrieved source'):
    warning = version_warning(rows, date)
    if warning:
        return result(warning, mode='Check the incident date')
    if tables:
        return result('Use the current jurisdiction rules and the type of complaint to check the filing forum. The original monetary limits in the Act text can differ from later rules.')
    return result('Here is the closest statutory text I found. Check the quoted conditions and the full section before deciding whether it applies to your case.', rows, mode)

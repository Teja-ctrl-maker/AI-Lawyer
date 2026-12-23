"""Build a transient consumer case graph from confirmed events and supplied materials."""
import datetime as dt
import re

from case_intelligence import fact_map
from consumer_graph import graph
from legal_retrieval import HISTORICAL_CPA

# Issue, event cues, evidence cues, statutory paths, question, missing material.
RULES = {
    'purchase': ('Transaction and parties', r'bought|purchased|paid|ordered|booked|hired|subscribed|invoice|sold me',
                 r'invoice|receipt|payment confirmation|order confirmation|bank statement|booking confirmation',
                 ('2(7)',), 'Who supplied what, to whom and for how much?',
                 'Identify the provider, amount paid and purpose of purchase from the order or payment record.'),
    'defect': ('Product fault', r'defect\w*|fault\w*|broke|broken|damage|malfunction\w*|stopped working|not working|damaged|cracked|vertical line|overheat\w*|exploded',
               r'inspection report|diagnostic\w*|technician.{0,15}report|service report|job sheet|repair report|photos?|videos?',
               ('2(10)', '39'), 'What failed, when, and what does the seller say caused it?',
               'Look for a dated inspection record or photo identifying the item and the reported fault.'),
    'service': ('Service or delivery problem', r'not delivered|never arrived|non.delivery|failed to deliver|delayed|delay|cancelled|not provided|poor service|failed repair|missed delivery|did not arrive|never delivered|not received|never received|never got it|charged twice|wrong item|different item|did not complete|unfinished|incomplete work|double charged|canceled',
                r'tracking|delivery record|service agreement|booking confirmation|service ticket|cancellation email|job sheet',
                ('2(42)', '2(11)', '39'), 'How did actual performance differ from the agreed service?',
                'Compare the agreed date or service terms with the delivery or service history.'),
    'representation': ('Advertised terms', r'advertised|advertisement|listing|misleading|false claim|misrepresented',
                       r'advertisement|listing|advert|product page|brochure',
                       ('2(28)', '2(47)'), 'Which specific statement influenced the purchase and how did reality differ?',
                       'Find the original offer as it appeared when you ordered and compare it with what you received.'),
    'response': ('Complaint and remedy', r'refund|replac\w*|warranty|repair|support|complain\w*|refused|denied|promised',
                 r'complaint.{0,15}(?:email|number|acknowledg\w*)|refund.{0,15}(?:email|message|refusal)|seller.{0,15}(?:chat|reply|message)|warranty|correspondence|support ticket',
                 ('39',), 'What did you request, what was offered and what actually happened?',
                 'Check the dated complaint, reply and any proof that the promised remedy was carried out.'),
    'injury': ('Reported harm beyond the item', r'injur\w*|burns?|hospital\w*|food poisoning|vomiting|damaged my (?:home|kitchen|house)',
               r'medical|hospital|treatment|discharge|repair estimate',
               ('2(22)', '82', '83'), 'Is there separate harm, and what connects it to this product?',
               'Keep dated treatment or damage records. Check other possible causes with a qualified professional.'),
}
STAGES = {
    'reported': 'Locate the acknowledgement and check whether this is a seller ticket, helpline grievance or Commission filing. Record its reference and next date before filing again.',
    'notice': 'Check who sent the notice, when you received it and any response deadline. Match each allegation to a document before replying.',
    'hearing': 'Check the hearing date and directions. Prepare a short chronology and number the supporting pages for each disputed fact.',
    'decision': 'Read the signed order, record when you received it and check compliance and review deadlines promptly with a qualified adviser.',
}


def matches(pattern, text):
    return bool(re.search(r'\b(?:' + pattern + r')\b', text, re.I))


def consumer_plan(record, documents, procedure):
    events = record['events']
    facts = '\n'.join(e['description'] for e in events)
    goal = record['goal']
    story = facts + '\n' + goal
    market = matches(r'seller|retailer|shopkeeper|dealer|marketplace|supplier|manufacturer|warranty|consumer (?:commission|complaint)|service provider|online store', facts)
    transaction = matches(RULES['purchase'][1], facts)
    dispute = matches(r'refund|replacement|warranty|consumer commission|money back', story)
    food = transaction and matches(r'restaurant|meal|food|platter', facts) and matches(r'vomiting|food poisoning|hospital\w*', facts)
    dispute = dispute or food or any(matches(RULES[key][1], facts)
                                     for key in ('defect','service','representation','response'))
    if not dispute or not (market or transaction):
        return None
    if (matches(r'business.to.business|b2b|commercial lease|milestone(?:s| payment)?', facts)
            and matches(r'company|corporate|commercial|business', facts)
            and not matches(r'personal use|household|consumer commission', facts)):
        return None
    if matches(r'salary|landlord|tenant|custody|employment|loan repayment|personal loan|lent money|stolen|theft|borrowed|inheritance', facts):
        if not market or not matches(r'refund|replac\w*|warranty|defect\w*|faulty|never delivered', facts):
            return None

    mapped = fact_map(record, documents)['rows']
    dates = [e['date'] for e in events if e.get('date')]
    historical = any(d < HISTORICAL_CPA for d in dates)
    material = [(i, note) for i, note in enumerate(record['evidence'], 1)
                if not note.startswith('User statement (unverified):')]
    issues, paths = [], {}
    # Context can identify expressly stated transaction terms but never becomes a dated event.
    context = ' '.join(record.get('context', []))
    parties = [role for role, terms in (
        ('Seller', r'seller|dealer|shopkeeper|retailer'),
        ('Manufacturer', r'manufacturer|brand service'),
        ('Marketplace', r'marketplace|online platform'),
        ('Service provider', r'service provider|restaurant|airline|electrician|repair centre|repair center|courier'),
    ) if matches(terms, facts)]
    edges = [[role, 'verify role in', 'purchase'] for role in parties]
    for key, (title, cue, proof, sections, question, action) in RULES.items():
        ids = [i for i, e in enumerate(events, 1) if matches(cue, e['description'])]
        contextual = key == 'representation' and matches(cue, context)
        if not ids and key != 'purchase' and not contextual:
            continue
        if key == 'injury' and not matches(r'product|goods|device|battery|laptop|food|restaurant|platter|meal|charger|appliance|exploded', facts):
            continue
        if contextual:
            edges.append(['context', 'relates to', key])
        pages, conflicts = {}, []
        for i in ids:
            row = mapped[i-1]
            conflicts.extend(row['conflicts'])
            for page in row['materials']:
                if matches(proof, page['excerpt']):
                    pages[page['ref']] = page
            if matches(r'disput\w*|denies|denied|claims?|alleges?|blamed|contradict\w*', row['fact']):
                conflicts.append(row['fact'])
            edges.append([f'E{i}', 'relates to', key])
        notes = [i for i, note in material if matches(proof, note) and not matches(
            r'no|missing|without|lost|unavailable|not|never|unrelated|different order|other purchase|cannot find|don.t have|do not have|need to obtain', note)]
        edges.extend([f'N{i}', 'reported for', key] for i in notes)
        edges.extend([ref, 'possible match', key] for ref in pages)
        status = ('Check disputed facts' if conflicts else 'Possible page match' if pages else
                  'Reported only' if notes else 'Evidence gap')
        if conflicts:
            action = 'Compare both accounts against original dated records. Keep unresolved differences visible.'
        elif pages or notes:
            action = 'Check the linked material against this question. Verify names, dates and identifiers before relying on it.'
        links = [] if historical else list(sections)
        for path in links:
            paths[path] = None
            edges.append([key, 'check provision', path])
        edges.append([key, 'affects', 'goal'])
        issues.append(dict(id=key, title=title, contextual=contextual, events=ids, pages=list(pages.values()), notes=notes,
                           question=question, conflicts=list(dict.fromkeys(conflicts)), status=status,
                           action=action, sections=links))

    stage = procedure.get('stage', 'unknown')
    flags = list(record['contradictions'])
    if food:
        flags.append('Illness following a meal does not establish the cause. Compare other exposures, timings and medical findings.')
    if historical:
        flags.append('An event predates 20 July 2020. Verify the applicable law before relying on the 2019 Act.')
    if len(dates) < len(events):
        flags.append('Confirm missing dates and the year before assessing deadlines.')
    timing = bool(dates and (dt.date.today() - dt.date.fromisoformat(min(dates))).days >= 700)
    if timing:
        flags.append('An event is close to or over two years old. Check limitation promptly. The earliest event may not start the clock.')
    commercial = matches(r'resale|commercial purpose|business use|for my business|business purposes|for my company|self.employ\w*|livelihood', facts)
    if commercial:
        flags.append('Check consumer status, purpose of purchase and any applicable livelihood exception before choosing this route.')
    resolved = matches(r'full refund received|received (?:a |the )?full refund|refunded in full|fully refunded', facts)
    if resolved:
        flags.append('A full refund is mentioned. Check what loss or request remains unresolved before seeking payment again.')
    promise = matches(r'promis\w*|agreed|offered', facts) and matches(r'replacement|replace', facts)
    if stage in STAGES:
        first = STAGES[stage]
    elif historical or timing:
        first = 'Identify when the dispute arose and get the applicable law and filing deadline checked promptly.'
    elif commercial:
        first = 'Clarify how the purchase was used, who used it and whether it was for resale or earning a livelihood.'
    elif resolved:
        first = 'Reconcile the refund against the amount paid. Identify any unresolved request before taking further steps.'
    elif record['contradictions'] or any(i['conflicts'] for i in issues):
        first = 'Compare the disputed statements with dated records before presenting either version as established.'
    elif food:
        first = 'Record meal and symptom times for each affected person and preserve medical records. Seek medical care promptly if anyone is still unwell.'
    elif not issues[0]['events']:
        first = issues[0]['action']
    elif promise and not matches(r'replacement (?:was )?(?:received|delivered|never arrived)|received (?:the |a )?replacement', facts):
        first = 'Check whether the replacement arrived and when. A promise to replace and a request for a refund are different.'
    elif matches(r'confirm the outcome|clarify the outcome|outcome you want', goal):
        first = 'Decide what you want the provider to do and what would resolve the problem.'
    else:
        gap = next((i for i in issues if i['status']=='Evidence gap'), None)
        first = gap['action'] if gap else 'Compare the records with the requested remedy and list what remains unresolved.'
    steps = [first]
    can_start = stage in ('starting', 'unknown') and not (historical or commercial or resolved)
    if can_start:
        steps.append('If unresolved, send the provider a dated account, your requested outcome and copies of relevant records. Keep proof of delivery.')
        steps.append('Consider the National Consumer Helpline for pre-litigation help. Check filing deadlines separately and do not assume a grievance stops the clock.')
    if not historical:
        for path in (['71'] if stage == 'decision' else ['35', '69'] if stage in ('unknown','starting','reported') else ['38']):
            paths[path] = None
            edges.append(['procedure', 'check provision', path])
        if can_start:
            steps.append('Before filing, verify the correct Commission, location and limitation period. Prepare party addresses, dates, requested relief and numbered supporting documents.')
    sources = {}
    for path in paths:
        source = graph().expand([path])[0]
        sources[path] = {k:source[k] for k in ('title','section','url','heading')}
    return dict(goal=goal, can_start=can_start, parties=parties, issues=issues, edges=edges, sections=sources, flags=flags, steps=steps,
                stage=stage, historical=historical)

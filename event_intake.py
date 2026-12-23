"""Separate story content from timeline actions before date extraction."""
import re


EVIDENCE = re.compile(
    r'\b(?:evidence|receipts?|invoices?|bills?|agreements?|documents?|witness(?:es)?|screenshots?|'
    r'photos?|pictures?|videos?|recordings?|cctv|proof|records?|emails?|chat logs?|messages?|reports?)\b', re.I)
ACTION = re.compile(
    r'\b(?:bought|took|paid|sent|called|ordered|delivered|received|made|went|spoke|gave|told|'
    r'filed|reported|returned|refused|promised|denied|stole|stolen|hit|threatened|failed|stopped|'
    r'broke|lost|saw|found|noticed|discovered|asked|requested|replied|emailed|contacted|'
    r'said|claimed|admitted|signed|transferred|charged|left|arrived|visited|occurred|happened|'
    r'cancelled|opened|closed|submitted|demanded|complained|rejected|responded|blocked|'
    r'was injured|was assaulted|was damaged|was missing|never got|did not|didn.t|has refused)\b', re.I)
BOUNDARY = re.compile(
    r'(?<!\bMr\.)(?<!\bMs\.)(?<!\bDr\.)(?<!\bRs\.)(?<!\bMrs\.)(?<!\bNo\.)(?<!\bvs\.)'
    r'(?<![ap]\.m\.)(?<=[.!?;])\s+|\n+', re.I)
# Only separate clauses with their own actor or time anchor. Keep shared objects,
# negation and reported speech with their original context.
CLAUSE = re.compile(
    r'(?:,\s*|\s+)(?:(?:and\s+then|then|and|but)\s+)?'
    r'(?=(?:at|around|on)\s+\d|the (?:next|following) day\b|'
    r'(?:I|we|he|she|they|the (?:seller|police|bank|company|shopkeeper|manager))\s+'
    r'(?:paid|received|called|refused|replied|sent|filed|returned|reported|denied|cancelled|visited|'
    r'asked|rejected|transferred|discovered|ordered|bought|contacted|emailed|complained|promised)\b)', re.I)
LABEL = re.compile(r'^(?:[-•*]\s*|\d+[.)]\s+)')


def classify(text):
    if re.match(r'^(?:the legal issues?|they also include|it should (?:also )?explain|'
                r'the listing stated|(?:the family|I|we|[A-Z]\w*) (?:believes?|suspects?|argues?))\b', text, re.I):
        return 'context'
    if re.match(r'^(?:the family|\w+) (?:also )?wants? to know\b', text, re.I):
        return 'asked'
    if re.match(r'^(?:what if|suppose|hypothetically|if only|if\b.*\b(?:would|will|might))\b', text, re.I):
        return 'context'
    if re.match(r'^(?:please (?:tell|explain|help|advise)|I want to know)\b', text, re.I):
        return 'asked'
    if re.match(r'^(?:what|when|where|who|how|why|which|can|could|should|will|do|is|does|am|would)\b',
                text, re.I) and text.endswith('?'):
        return 'asked'
    if re.match(r'^(?:goal|desired outcome|relief sought|remedy sought)\s*:|'
                r'^(?:I|we|he|she|they|[A-Z][a-z]+)\s+(?:now\s+)?(?:want|wants|seek|seeks|would like|need|needs)\b',
                text, re.I) and not ACTION.search(text):
        return 'goals'
    if re.match(r'^(?:I live in|we live in|I reside in|location\s*:|city\s*:)', text, re.I) and not ACTION.search(text):
        return 'locations'
    if re.match(r'^(?:evidence|documents|proof|attachments)\s*:', text, re.I):
        return 'evidence'
    if EVIDENCE.search(text) and re.match(
            r'^(?:(?:I|we|they|he|she|[A-Z][a-z]+) (?:still )?(?:have|has|kept|possess|hold)|'
            r'there (?:is|are)|my evidence|available evidence|no |copy of |the evidence|the documents|'
            r'(?:invoice|receipt|bill|photo|screenshot|cctv|document)s?\b)', text, re.I) and not ACTION.search(text):
        return 'evidence'
    if not ACTION.search(text) and re.match(
            r'^(?:I am from |my (?:address|occupation|age|phone number) is |'
            r'(?:the |my )?\w+ (?:is|was) (?:a |an |worth |located in )|'
            r'(?:evidence|proof|documents|background|questions|desired outcome)\s*[:.]?$)', text, re.I):
        return 'context'
    if not ACTION.search(text) and re.match(
            r'^(?:my name is|I am (?:a |an |\d+)|we are (?:a |an )|the (?:key|core|main) issues?'
            r'|the AI\b|background\b|context\b|the (?:product|price|model|colour|color|warranty|listing) (?:is|was|stated)'
            r'|it (?:is|was) (?:a |an |red|blue|black|white)|(?:case|incident|timeline|events|facts|details|story)\s*:?\s*$)',
            text, re.I):
        return 'context'
    return 'events'


def split_story(story):
    notes = {key: [] for key in ('context', 'asked', 'goals', 'locations', 'evidence')}
    actions = []
    parts = re.split(r'(?:,\s*|\s+(?:and|but)\s+)(?=(?:I|we) (?:want|need|would like|'
                     r'have (?:a |the |my )?(?:receipt|invoice|screenshot|proof|evidence))\b)', story, flags=re.I)
    for original in (line for part in parts for line in BOUNDARY.split(part)):
        text = LABEL.sub('', original.strip())
        if not text or text.startswith('Additional clarification from the user ('):
            continue
        kind = classify(text)
        if kind != 'events':
            notes[kind].append(text)
            continue
        start = 0
        # Limit the search for each predicate to its own clause.
        matches = list(CLAUSE.finditer(text))
        for i, match in enumerate(matches):
            left = text[start:match.start()]
            if not ACTION.search(left):
                continue
            right = text[match.end():matches[i+1].start() if i+1 < len(matches) else None]
            if re.match(r'^(?:at|on|around|the next|the following)\b', right, re.I) and i+1 < len(matches):
                right = text[match.end():matches[i+1].end()+60]
            if not ACTION.search(right):
                continue
            if re.search(r'\b(?:said|told|claimed|denied|promised|reported that|if|whether)\b', left, re.I):
                continue
            if re.match(r'^(?:at|on|around)\s+\d', right, re.I) and not re.search(
                    r'\b(?:and|then|but)\b', match.group(), re.I) and ',' not in match.group():
                continue
            actions.append((left.strip(), bool(start)))
            start = match.end()
        actions.append((text[start:].strip(), bool(start)))
    return actions, notes

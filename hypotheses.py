"""Generate review questions from confirmed facts. Never add generated claims to the record."""
import datetime as dt
import re

from consumer_graph import graph
from legal_retrieval import HISTORICAL_CPA


# These are factual alternatives only. They cannot introduce a legal provision.
FACT_TESTS = (
    ('payment', r'\b(repaid|repayment|lent|cash installments|partial payment|instalments?|unpaid balance)\b',
     'Was the payment for this particular obligation?',
     'The money could be a partial repayment or an advance linked to the disputed amount.',
     'A transfer alone may relate to another transaction. An alleged cash repayment may be disputed.',
     'Make a dated ledger of amounts due and received. Match each entry to its reference, acknowledgement and stated purpose.'),
    ('terms', r'\b(verbal(?:ly)?|oral agreement|amendments?|amended|addendum|milestones?)\b',
     'Which terms were actually agreed at the time?',
     'Messages, payments or work performed may clarify a disputed term or a later change.',
     'A proposal, draft or temporary concession may never have become a continuing commitment.',
     'Compare each dated version with the replies and performance that followed. Mark any term that nobody accepted.'),
    ('authenticity', r'\b(forged|forgery|signature|never signed|backdat\w*|altered|fabricat\w*)\b',
     'Can the original document and its history be verified?',
     'A discrepancy might indicate a different version or a later change.',
     'An effective date can differ from the signing date. A difference alone cannot establish fabrication.',
     'Preserve originals and lawful copies with their history. Never create, edit or backdate evidence. Ask a qualified expert about disputed signatures.'),
    ('attribution', r'\b(anonymous|reviewer|posted|one.star review|account denies|impersonat\w*)\b',
     'What connects the statement to a particular person?',
     'The original post, context and dated correspondence may help establish its origin.',
     'A similar name, profile or cropped image may point to the wrong person.',
     'Preserve the original link, visible date and complete context. Do not publicly accuse anyone based on a display name.'),
    ('sequence', r'\b(termination|terminated|dismissed|demoted|retaliation|transferred to a lower role)\b',
     'When was the decision actually made?',
     'A decision made after a complaint might warrant closer examination of the stated reasons.',
     'The decision may have been documented before the complaint and only communicated later.',
     'Compare the complaint acknowledgement, earlier assessments and decision records that you lawfully hold. Separate decision dates from delivery dates.'),
    ('identity', r'\b(trademark|trade mark|logo)\b',
     'Who used which version and when?',
     'Dated listings and packaging may show earlier use of a particular design.',
     'A recent redesign, different category or undated image may weaken that comparison.',
     'Compare dated sales records and original designs with the exact mark, goods and dates in the notice.'),
)


def hypotheses(record, analysis, candidates):
    events = record['events']
    dates = [e['date'] for e in events if e.get('date')]
    unknown = len(dates) != len(events)
    stage = analysis['procedure']['stage']
    plan = analysis.get('consumer_case')
    rows = []

    def add(key, priority, title, ids, argument, objection, check, sections=(), source=None):
        refs = []
        for section in sections:
            if section not in graph().nodes:
                return
            item = graph().expand([section])[0]
            refs.append({k:item[k] for k in ('title','section','url')})
        if source:
            refs.append({k:source[k] for k in ('title','section','url')})
        linked = sorted(set(ids))
        rows.append(dict(key=key, priority=priority, title=title, events=linked,
                         argument=argument, objection=objection, check=check, sources=refs))

    def locate(pattern):
        return [i for i,e in enumerate(events,1) if re.search(pattern,e['description'],re.I)]

    if record.get('contradictions'):
        add('conflict', 0, 'Which version is supported?', [],
            'The accounts may describe different events, times or viewpoints.',
            'The accounts may genuinely conflict. Do not silently choose the more convenient version.',
            'Compare the original records side by side and explain what is still uncertain.')

    if plan and not plan['historical']:
        issues = {item['id']: item for item in plan['issues']}

        def ids(*keys):
            return [i for k in keys if k in issues for i in issues[k]['events']]

        if stage == 'decision':
            add('order', 0, 'Is the problem compliance with an existing order?', locate(r'\border\b'),
                'If a Consumer Commission directed a specific action that remains due, check enforcement.',
                'A seller’s reply is not a Commission order. A stay, compliance or a challenge to the decision changes the question.',
                'Check the issuing body, signed directions, due dates, payments and any stay with an advocate.', ['71'])
        elif stage in ('starting','unknown','reported') and (unknown or any(
                (dt.date.today()-dt.date.fromisoformat(d)).days >= 700 for d in dates)):
            add('time', 0, 'Which date starts the filing period?', [i for i,e in enumerate(events,1)
                if not e.get('date') or e['date']==min(dates,default=None)],
                'The purchase, failure and refusal dates may have different significance. If late, check whether a documented reason for delay can be considered.',
                'Later correspondence alone may not restart time. Acceptance of a late complaint is not automatic.',
                'Collect the first complaint, replies and any filing acknowledgement. Have the cause of action and deadline checked promptly.', ['69'])

        commercial = locate(r'\b(resale|commercial|business|self.employ\w*|livelihood|company use)\b')
        if commercial:
            add('purpose', 0, 'Was the purchase for a livelihood or for trade?', commercial,
                'For goods, check whether you used them exclusively to earn your livelihood through self-employment.',
                'Resale or commercial use may undermine consumer status. A business invoice alone does not describe actual use.',
                'Identify who used the goods, how the activity was run and whether the goods were resold.', ['2(7)'])

        offer = locate(r'\b(replac\w*|refund\w*|reimburse\w*)\b')
        if offer:
            add('remedy', 1, 'Was a remedy only requested, offered or actually completed?', offer,
                'A promise, dispatch or pending refund may leave the underlying problem unresolved.',
                'A matching delivery receipt, settled credit or accepted settlement may reduce or resolve the outstanding request.',
                'Match the promised date and amount with the delivery record or final bank entry. Identify any remaining loss without counting it twice.', ['39'])

        service = locate(r'\b(repair\w*|servic\w*|warranty|installation|technician|maintenance)\b')
        if service and 'defect' in issues:
            add('independent_service', 1, 'Could the repair be a separate issue?', service+ids('defect'),
                'Even if the original fault is disputed, a specific repair or installation obligation may have been performed poorly.',
                'An inspection alone does not establish a repair obligation. The work may have been excluded or properly completed.',
                'Compare agreed work, coverage and dates with job sheets and the condition before and after service.', ['2(42)','2(11)'])

        if 'defect' in issues:
            add('cause', 1, 'Was the fault present before later use or damage?', ids('defect','purchase'),
                'An early complaint and consistent technical observations could support a fault in the item as supplied.',
                'Later damage, installation or use could explain the same symptoms. Timing alone cannot settle the cause.',
                'Check serial numbers, condition at delivery, first failure and the technician’s actual findings.', ['2(10)','39'])

        if 'service' in issues:
            add('performance', 1, 'Does the record show actual performance?', ids('service'),
                'A completed status in a system can differ from the service or delivery actually received.',
                'The provider may have evidence of delivery, an agreed change or an exclusion from its obligations.',
                'Compare the precise promise with tracking, recipient identity and timestamps or service completion records.', ['2(42)','2(11)'])

        if 'representation' in issues:
            add('offer', 2, 'Did the original offer differ from what was supplied?', ids('representation','purchase'),
                'A specific claim in the offer may provide a separate point to examine even if the product works.',
                'The description may have applied to another version or included qualifications visible before purchase.',
                'Compare the dated listing and qualifications with the exact model and order confirmation.', ['2(28)','2(47)'])

        if 'injury' in issues:
            add('harm', 1, 'Can the separate harm be linked to the product?', ids('injury','defect'),
                'Records of harm beyond damage to the product itself may justify a separate product liability review.',
                'Other exposures or causes could explain the harm. Sequence alone is insufficient.',
                'Review the product or batch identifier, medical or damage records and alternative causes with an appropriate professional.', ['2(22)','83','87'])

    # For other topics, pair the curated applicability test with its limiting condition.
    index = {s['id']:s for s in candidates}
    for law in analysis['laws']:
        src = index.get(law['source_id'])
        if not src or law['support'] not in ('supported','conditional'):
            continue
        if src['id'].startswith('cpa-') and (plan or any(d < HISTORICAL_CPA for d in dates)):
            continue
        if src.get('effective_from') and any(d < src['effective_from'] for d in dates):
            continue
        if src.get('case_stage') == 'follow_up' and stage in ('unknown','starting'):
            continue
        if all(src.get(k) for k in ('issue','when_to_use','do_not_use_when','helpful_material','url')):
            add(src['id'], 2 if law['support']=='supported' else 3, src['issue'], [],
                src['when_to_use'], src['do_not_use_when'], src['helpful_material'], source=src)

    if not plan and not locate(r'\b(rape|sexual assault|sexual abuse|domestic violence|throat|immediate danger|child abuse)\b'):
        for key, pattern, title, argument, objection, check in FACT_TESTS:
            if key == 'sequence' and not locate(r'\b(employee|employer|company|manager|supervisor|HR|job|workplace)\b'):
                continue
            if key == 'sequence' and locate(r'\b(lease|tenancy|landlord)\b'):
                continue
            matches = locate(pattern)
            if matches:
                add(key, 0 if key == 'authenticity' else 2, title, matches, argument, objection, check)
    if not rows:
        add('facts', 0, 'What could change the assessment?', [],
            'A dated record or first-hand account may clarify what happened.',
            'A missing detail is not proof of fault. The available sources may not cover these facts.',
            'Identify the disputed action, date, who observed it and what you want resolved. Check the applicable law before relying on a provision.')
    # Surface procedural risks first. For equal priority, show disputed events
    # before other issues without treating conflict as a measure of legal strength.
    disputed = {i for row in (plan or {}).get('issues', []) if row['conflicts'] for i in row['events']}
    rows.sort(key=lambda x:(x['priority'], not disputed.intersection(x['events'])))
    return {'items':rows, 'unknown_dates':unknown, 'historical':bool(plan and plan['historical']),
            'stage':stage, 'conflicts':record.get('contradictions', [])}

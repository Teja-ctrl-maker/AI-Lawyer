"""Stage- and forum-specific drafts. The user identifies the proceeding explicitly."""
from court_pleadings import HEADS, add_court_forms
CPA = 'https://www.indiacode.nic.in/bitstream/123456789/12808/1/the_consumer_protection_act%2C_2019_no._35_of_2019_date_09.08.2019.pdf'
CPC = 'https://www.indiacode.nic.in/bitstream/123456789/2191/1/aA1908-05.pdf'
RULES = 'https://consumeraffairs.gov.in/public/upload/files/Consumer%20Commission%20Rules%20%26%20General%20Rules_1732703661.pdf#page=12'
PORTAL = 'https://e-jagriti.gov.in/static/media/'
DISTRICT = 'District Consumer Commission • contested original complaint'
STATE = 'State Consumer Commission • original complaint under Section 47(1)(a)(i) or (ii)'
APPELLATE = 'State Consumer Commission • appellate order'
NATIONAL = 'National Consumer Commission • consumer order'
CIVIL = 'Civil court • original contested civil decree under the CPC'
PENDING = 'District Consumer Commission • pending complaint'
CONSUMER = [DISTRICT, STATE, APPELLATE, NATIONAL]
SPECIAL = {}
ORDER = {'order': 'Issuing forum, case number, order date, receipt and certified copy details',
         'operative': 'Exact operative directions and paragraph numbers'}
TIME = {'timing': 'Limitation calculation, proposed filing date and any delay application'}
DEPOSIT = {'deposit': 'Amount ordered against appellant, applicable deposit and proof, or reason inapplicable'}
GROUNDS = {'grounds': 'Distinct concise grounds of objection, one per line, without narrative'}
QUESTION = {'question': 'Precisely state each substantial question of law, one per line'}


def register(name, routes, title, law, fields, help_text, *, source=CPA, guide=None,
             stages=('decision',), roles=('Applicant', 'Respondent'), target=None, check='', family=''):
    SPECIAL[name] = dict(layout='pleading', routes=routes, stages=stages, title=title,
                         law=law, roles=roles, target=target, source=source, guide=guide, check=check, family=family,
                         help=help_text, parties=[role + ' • full name, role and service address' for role in roles],
                         action='Precise relief requested in this application or appeal',
                         fields={'forum': 'Filing forum and bench location', **fields})


def appeal(name, route, target, law, extra, help_text, guide=None):
    register(name, [route], 'MEMORANDUM OF ' + name.upper(), law, {**ORDER, **TIME, **extra, **GROUNDS},
             help_text, roles=('Appellant', 'Respondent'), target=target,
             source=CPC if route == CIVIL else CPA, guide=guide)


appeal('First appeal to State Commission', DISTRICT, 'State Consumer Disputes Redressal Commission',
       'Section 41, Consumer Protection Act, 2019', DEPOSIT,
       'Check the 45-day period from the order, certified copy and supporting documents. If ordered to pay, check the 50% deposit. Exclude mediated settlements under Section 81(1).', RULES)
appeal('First appeal to National Commission', STATE, 'National Consumer Disputes Redressal Commission',
       'Section 51(1), Consumer Protection Act, 2019', DEPOSIT,
       'Only for the specified original jurisdiction. Check the 30-day period from the order and 50% deposit if ordered to pay. Prepare the index, dates, parties, certified order and affidavit.',
       PORTAL + 'FA_Filing.c725ae8bee5b007cc9d8.pdf#page=8')
appeal('Second appeal to National Commission', APPELLATE, 'National Consumer Disputes Redressal Commission',
       'Section 51(2)–(4), Consumer Protection Act, 2019',
       {'original': 'District Commission order and first appeal history', **QUESTION},
       'Requires a substantial question of law. Verify maintainability, time and filing requirements separately.')
appeal('Civil first appeal', CIVIL, None, 'Section 96 and Order XLI Rule 1, Code of Civil Procedure, 1908',
       {'valuation': 'Appellate jurisdiction, valuation, court fee and judgment copy',
        'security': 'Money decree deposit or security, where applicable'},
       'Check the appellate court and local rules. Exclude consent decrees, special statutes and barred appeals.')

for civil in (False, True):
    register('Civil execution application' if civil else 'Consumer execution application',
             [CIVIL] if civil else CONSUMER, 'APPLICATION FOR EXECUTION',
             'Order XXI Rules 10 and 11(2), Code of Civil Procedure, 1908' if civil else
             'Section 71, Consumer Protection Act, 2019 read with Order XXI, Code of Civil Procedure, 1908, as applicable',
             {**ORDER, 'appeals': 'Appeals, modifications, stay orders and present enforceability',
              'credits': 'Payments, partial performance, adjustments and dates',
              'earlier': 'Previous execution applications, dates and results',
              'balance': 'Outstanding performance or amount, ordered interest calculation and cross-decrees',
              'costs': 'Costs awarded and balance due',
              'against': 'Person against whom execution is sought',
              'method': 'Mode of assistance requested and property schedule if relevant', **TIME},
             ('Verify the competent executing court and any transfer.' if civil else
              'Identify the Commission whose operative order is to be enforced. Check the order copy, index and supporting affidavit.') +
             ' Check any stay and credit all performance. Do not add interest beyond the order.',
             source=CPC if civil else CPA, guide='https://aphc.gov.in/docs/6_20241130055515.pdf#page=296' if civil else PORTAL + 'EA_Filing.be25eea8b5c1962d1c22.pdf#page=7',
             roles=('Decree holder', 'Judgment debtor') if civil else ('Applicant seeking enforcement', 'Party directed to comply'))

for level, routes, section in [('District', [DISTRICT], 40), ('State', [STATE, APPELLATE], 50), ('National', [NATIONAL], 60)]:
    register(level + ' Commission review application', routes, 'APPLICATION FOR REVIEW',
             f'Section {section}, Consumer Protection Act, 2019',
             {**ORDER, **TIME, 'error': 'Error apparent on the face of the record, exact page and paragraph',
              'correction': 'Specific correction and effect on the operative direction'},
             'For an apparent record error before the same Commission. Check the 30-day period from the order and affidavit requirements.',
             guide=PORTAL + 'RA_Filing.a49eb12295d8e3d664cc.pdf#page=7' if level == 'National' else None)

for route, section, level in [(DISTRICT, '41', 'State'), (STATE, '51(1)', 'National')]:
    register('Delay condonation for appeal to ' + level + ' Commission', [route],
             'APPLICATION FOR CONDONATION OF DELAY IN FILING FIRST APPEAL',
             f'Section {section}, Consumer Protection Act, 2019',
             {**ORDER, **TIME, 'delay': 'Exact delay in days and calculation',
              'cause': 'Sufficient cause covering the delay, dated steps and supporting records'},
             'Link the first appeal, verify the computation and prepare a separate supporting affidavit.',
             target=level + ' Consumer Disputes Redressal Commission')

register('Stay pending civil appeal', [CIVIL], 'APPLICATION FOR STAY OF EXECUTION PENDING APPEAL',
         'Order XLI Rule 5, Code of Civil Procedure, 1908',
         {**ORDER, 'appeal': 'Pending appeal number, court, filing date and execution status',
          'loss': 'Substantial loss likely without a stay', 'promptness': 'Promptness and explanation of any delay',
          'security': 'Security offered, deposit and supporting proof'},
         'Use in the appellate court for a pending civil appeal. Filing an appeal alone does not stay execution.', source=CPC)
register('Interim relief in District Commission', [PENDING], 'APPLICATION FOR INTERIM RELIEF',
         'Section 38(8), Consumer Protection Act, 2019',
         {'pending': 'Registered complaint number, parties, current status and next listing',
          'urgency': 'Urgency, risk before disposal and evidence', 'scope': 'Temporary measure sought and duration'},
         'Only for a pending District Commission complaint. Verify notice and affidavit requirements.',
         stages=('reported', 'notice', 'hearing'))


add_court_forms(register)

HEADINGS = {
    **HEADS,
    'order': 'Order or decree and copy particulars', 'operative': 'Operative directions',
    'timing': 'Limitation', 'deposit': 'Statutory deposit', 'original': 'Original proceedings',
    'valuation': 'Jurisdiction, valuation and court fee', 'security': 'Deposit and security',
    'error': 'Error apparent on the record', 'correction': 'Correction sought',
    'delay': 'Period of delay', 'cause': 'Sufficient cause and supporting records',
    'appeal': 'Pending appeal and execution status', 'loss': 'Substantial loss',
    'promptness': 'Absence of unreasonable delay', 'pending': 'Pending complaint',
    'urgency': 'Urgency and supporting evidence', 'scope': 'Scope and duration',
}


def pleading(spec, procedure, value, facts, latest):
    route = value('route')
    if procedure.get('stage') not in spec['stages'] or route not in spec['routes']:
        raise ValueError('Confirm the filing stage and the correct forum or order type before drafting.')
    if spec['check'] and value('checked_route') != spec['check']:
        raise ValueError('Check the legal route with counsel and confirm it before preparing this draft.')
    if 'question' in spec['fields'] and not value('question'):
        raise ValueError('Identify a substantial question of law with counsel before preparing this second appeal.')
    forum = value('forum', '[bench and location]')
    if spec['target']:
        forum = spec['target'] + ', ' + forum
    roles = spec['roles']
    blocks = ['UNSIGNED DRAFT FOR ADVOCATE REVIEW', 'BEFORE ' + forum,
              value('reference', '[Proceeding number and year / parent case reference]'),
              value('sender', '[Full name and address]') + '\n… ' + roles[0], 'VERSUS',
              value('recipient', '[Full name and address]') + '\n… ' + roles[1],
              spec['title'], spec['law']]
    if value('subject'):
        blocks.append(value('subject'))
    if spec['family']:
        blocks.extend(['SYNOPSIS', value('synopsis', '[Summarise the matter and relief sought]')])
        if 'custody' in spec['fields']:
            blocks.append('Custody and bail status: ' + value('custody', '[Confirm dates and status]'))
    blocks.extend(['THE ' + roles[0].upper() + ' RESPECTFULLY SUBMITS',
                   'LIST OF DATES AND MATERIAL FACTS' if spec['family'] else 'RELEVANT FACTS', facts])
    if latest:
        blocks.extend(['PROCEDURAL HISTORY', latest])
    execution = spec['title'] == 'APPLICATION FOR EXECUTION'
    if execution:
        blocks.extend(['PARTICULARS OF EXECUTION', 'Case reference | ' + value('reference', '[Original case number]'),
                       'Parties | ' + value('sender', '[Applicant]') + ' versus ' + value('recipient', '[Respondent]')])
    for key, label in spec['fields'].items():
        if key in ('forum', 'synopsis', 'custody'):
            continue
        content = value(key, '[' + label + ']')
        if execution:
            blocks.append(label + ' | ' + content)
        elif key in ('grounds', 'question'):
            blocks.append('GROUNDS' if spec['family'] else
                          'GROUNDS OF APPEAL' if key == 'grounds' else 'SUBSTANTIAL QUESTIONS OF LAW')
            blocks.extend(f'{i}. {line}' for i, line in enumerate(
                (s.strip() for s in content.splitlines() if s.strip()), 1))
        else:
            blocks.append(HEADINGS[key].upper())
            blocks.append(content)
    blocks.extend(['PRAYER', 'In these circumstances, the ' + roles[0].lower() +
                   ' respectfully requests the following relief:\n' + value('demand', '[Specify the exact order sought]'),
                   'VERIFICATION', 'I, [name and capacity], verify that the facts in [identify paragraphs] are true to my knowledge and those in [identify paragraphs] are based on [identify records] which I believe to be true.',
                   'Place: [place]     Date: [date]\nSignature: ____________________  ' + roles[0],
                   'INDEX OF ANNEXURES'])
    attachments = value('enclosures')
    if not attachments or attachments.casefold() == 'none':
        blocks.append(attachments or '[Identify only the documents actually enclosed and their page ranges.]')
    else:
        blocks.extend(f'Annexure {i} — {line}' for i, line in enumerate(
            (s.strip() for s in attachments.splitlines() if s.strip()), 1))
    return blocks

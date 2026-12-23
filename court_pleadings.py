"""Court-specific prompts for BNSS and Article 226 drafts, separate from consumer filings."""
BNSS = 'https://www.indiacode.nic.in/bitstream/123456789/21920/1/the_bharatiya_nagarik_suraksha_sanhita%2C_2023.pdf'
CONSTITUTION = 'https://www.indiacode.nic.in/bitstream/123456789/19151/1/constitution_of_india.pdf#page=113'
APPEAL_GUIDE = 'https://delhihighcourt.nic.in/web/node/1497'
BAIL_GUIDE = 'https://delhihighcourt.nic.in/files/2026-05/notifications-and-practice-directions/practice_direction_183_dated_26.05.pdf'
WRIT_GUIDE = 'https://highcourtchd.gov.in/sub_pages/left_menu/Rules_orders/high_court_rules/vol5/chap4parTFV5.pdf'
ACTIVE = ('starting', 'reported', 'notice', 'hearing', 'decision')
CRIMINAL_CHECK = ('I have checked BNSS applicability, including Section 531, special statutes and the selected court. '
                  'This is not a saved CrPC proceeding.')
CRIME = {'crime': 'FIR or complaint number, date, police station, alleged offences and case number'}
CONVICTION = {**CRIME, 'judgment': 'Trial court, judgment date, sentencing order, findings, sentence, fine and copies',
              'custody': 'Custody since, surrender, jail, bail status and period of release',
              'admissibility': 'Right of appeal, forum, plea, sentence and any statutory restrictions'}
BAIL = {**CRIME, 'status_case': 'Investigation or trial stage, relevant dates and cooperation',
        'history': 'All prior criminal cases, FIRs, police stations, provisions and outcomes',
        'prior_bail': 'All previous or pending bail applications, dates, courts, results and changed circumstances',
        'process': 'Warrants, proclamation, prior defaults and compliance',
        'conditions': 'Proposed conditions, attendance, witness safety and protection of evidence'}
WRIT = {'standing': 'Petitioner’s standing, affected right and respondents’ public functions',
        'territory': 'Facts connecting the cause of action to this High Court',
        'remedies': 'Alternative remedies, steps taken and reasons for approaching the High Court',
        'related': 'Prior and pending petitions on this matter, courts, numbers and outcomes',
        'delay_note': 'Chronology, urgency and explanation of delay, if any',
        'points': 'Specific questions of law and constitutional or statutory basis'}
HEADS = dict(crime='Case particulars', judgment='Conviction and sentence', custody='Custody and bail status',
             admissibility='Maintainability and appellate jurisdiction', status_case='Procedural status',
             history='Criminal antecedents', prior_bail='Previous bail proceedings', process='Coercive process and compliance',
             conditions='Proposed safeguards', risk='Basis of apprehension', pending_appeal='Pending criminal appeal',
             suspension='Reasons for suspension and notice to prosecution', standing='Standing and right affected',
             territory='Territorial jurisdiction', remedies='Alternative remedies', related='Earlier proceedings',
             delay_note='Delay and urgency', points='Questions of law', duty='Public duty and demand',
             challenged='Impugned action and record', detention='Detention and custodian',
             authority='Authority for detention and steps taken', interim='Interim relief and reasons',
             synopsis='Synopsis', grounds='Grounds')


def add_court_forms(register):
    def add(name, route, title, law, fields, help_text, check, guide, *,
            target=None, stages=('decision',), roles=('Applicant', 'Respondent'), writ=False):
        register(name, [route], title, law,
                 {'synopsis': 'Short synopsis identifying the issue and requested relief', **fields,
                  'grounds': 'Separate grounds with supporting record references, one per line'},
                 help_text, source=CONSTITUTION if writ else BNSS, guide=guide, target=target,
                 stages=stages, roles=roles, check=check, family='writ' if writ else 'criminal')

    for forum, route, section in [
            ('Court of Session', 'Magistrate conviction • contested trial outside BNSS 415(2)', '415(3)(a)'),
            ('High Court', 'Sessions or Additional Sessions Judge • contested trial conviction', '415(2)')]:
        add('Criminal appeal to ' + forum, route, 'PETITION OF CRIMINAL APPEAL',
            f'Sections {section} and 423, Bharatiya Nagarik Suraksha Sanhita, 2023',
            {**CONVICTION, 'timing': 'Copy application, receipt, filing date, limitation and any delay'},
            'Check Sections 416–417 and judgment copies. For a Magistrate trial check whether anyone at the same trial received over seven years. Delhi filing guidance is an example.',
            CRIMINAL_CHECK, APPEAL_GUIDE, target=forum, roles=('Appellant', 'Respondent'))

    add('Suspension of sentence pending appeal', 'Convicted person • criminal appeal already pending',
        'APPLICATION FOR SUSPENSION OF SENTENCE PENDING APPEAL',
        'Section 430(1), Bharatiya Nagarik Suraksha Sanhita, 2023',
        {**CONVICTION, 'pending_appeal': 'Appellate court, appeal number, admission and listing',
         'suspension': 'Sentence remaining, reasons, prosecutor hearing requirements and conditions sought'},
        'Identify the pending appeal. Distinguish suspension of sentence from suspension of conviction.',
        CRIMINAL_CHECK, APPEAL_GUIDE, stages=('decision', 'hearing'))
    for anticipatory in (True, False):
        check = CRIMINAL_CHECK
        if anticipatory:
            check += ' I have checked the Section 482(4) exclusions for BNS Sections 65 and 70(2) and other applicable bars.'
        add('Anticipatory bail' if anticipatory else 'Regular bail in custody',
            'Before arrest • apprehension of arrest for a non-bailable offence' if anticipatory else
            'Accused in custody • before conviction',
            'APPLICATION FOR ANTICIPATORY BAIL' if anticipatory else 'APPLICATION FOR REGULAR BAIL',
            ('Section 482' if anticipatory else 'Section 483(1)(a)') + ', Bharatiya Nagarik Suraksha Sanhita, 2023',
            {**BAIL, **({'risk': 'Specific basis for apprehension of arrest and applicable restrictions'} if anticipatory else
                        {'custody': 'Arrest date, remand, jail, custody duration and earlier release'})},
            'High Court or Court of Session only. Check prosecutor notice and disclosure affidavit requirements. Delhi guidance is an example.',
            check, BAIL_GUIDE, stages=ACTIVE if anticipatory else ACTIVE[1:])

    for remedy, route, fields in [
            ('Mandamus', 'Public authority • failure to perform a public duty',
             {'duty': 'Source of duty, representations, dates, refusal or inaction and specific act requested'}),
            ('Certiorari', 'Public authority or tribunal • challenged decision',
             {'challenged': 'Decision maker, order number, date, affected findings and reviewable error'}),
            ('Habeas corpus', 'Detention • challenge to legality of custody',
             {'detention': 'Person detained, relationship, last known location, date and custodian',
              'authority': 'Basis of custody if known, efforts to locate the person and response'})]:
        add('Writ of ' + remedy, route, ('CRIMINAL' if remedy == 'Habeas corpus' else 'CIVIL') +
            ' WRIT PETITION FOR ' + remedy.upper(), 'Article 226, Constitution of India',
            {**fields, **WRIT, 'interim': 'Interim protection requested and reasons, if applicable'},
            ('Seek urgent local legal assistance for detention. ' if remedy == 'Habeas corpus' else '') +
            'Check local nomenclature, affidavit and annexure rules. Punjab and Haryana rules are an example.',
            'I have checked the High Court, territorial connection and selected writ remedy.',
            WRIT_GUIDE, target='High Court', stages=ACTIVE, roles=('Petitioner', 'Respondent'), writ=True)

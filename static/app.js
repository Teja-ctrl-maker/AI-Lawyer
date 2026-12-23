'use strict';
const $=id=>document.getElementById(id);
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let config,caseId=null,record=null,analysis=null,sourceList=[],demo=false,busy=false,unlocked=0;
function notice(text){$('notice').textContent=text;}
let guestToken = null;
let accountUsername = null;
let idleTimer;
let lockedButtons = [];
let pluginRun = null;
let pluginTimer;
const legalActs = new Map();
let legalLibraryEntries = [];
let questionSources = [];
let consumerLinks = {};

function showLegalEntry() {
    const entry = legalLibraryEntries.find(item => item.id === $('legalEntries').value);
    $('legalEntryTitle').textContent = entry?.label ?? '';
    $('legalEntryText').textContent = entry?.text ?? '';
    $('legalEntryText').hidden = !entry;
    $('legalSourcePage').hidden = !entry;
    const amendment = entry?.amendment;
    $('legalAmendment').hidden = !amendment;
    if (entry) $('legalSourcePage').href = entry.url;
    if (amendment) {
        $('legalAmendmentDate').textContent = `Text as amended from ${amendment.effective_from}. `;
        $('legalAmendmentSource').href = amendment.source;
        $('legalCommencement').href = amendment.commencement;
    }
}

function filterLegalEntries() {
    const query = $('legalQuery').value.trim().toLowerCase();
    const section = /^(?:section\s+|§\s*)?(\d+)(?:\s*\(.*\))?$/u.exec(query);
    const schedule = /^schedule\s+(1|2|i|ii)$/i.exec(query);
    const terms = query.split(/\s+/);
    const matches = legalLibraryEntries.filter(entry => {
        if (section) return entry.id === `section-${Number(section[1])}`;
        if (schedule) return entry.id === `schedule-${['1', 'i'].includes(schedule[1]) ? 1 : 2}`;
        const searchable = `${entry.label} ${entry.text}`.toLowerCase().replace(/\s+/g, ' ');
        return terms.every(term => searchable.includes(term));
    });
    const select = $('legalEntries');
    select.replaceChildren(...matches.map(entry => new Option(entry.label, entry.id)));
    select.disabled = !matches.length;
    $('legalSearchStatus').textContent = matches.length
        ? `${matches.length} of ${legalLibraryEntries.length} entries`
        : 'No matching sections or schedules.';
    showLegalEntry();
}

async function loadLegalAct() {
    const select = $('legalAct');
    const id = select.value;
    $('legalIndiaCode').href = select.selectedOptions[0].dataset.indiaCode;
    legalLibraryEntries = [];
    $('legalEntries').replaceChildren();
    $('legalEntries').disabled = true;
    $('legalQuery').disabled = true;
    $('legalEdition').textContent = '';
    $('legalSearchStatus').textContent = 'Loading the Act…';
    showLegalEntry();
    try {
        if (!legalActs.has(id)) {
            const response = await fetch('/api/legal/' + id);
            if (!response.ok) throw new Error('Act unavailable');
            legalActs.set(id, await response.json());
        }
        if (select.value !== id) return;
        const act = legalActs.get(id);
        $('legalEdition').textContent = act.edition;
        legalLibraryEntries = [
            ...act.sections.map(entry => ({...entry, id: `section-${entry.number}`,
                label: `Section ${entry.number}. ${entry.heading}`, url: `${act.source}#page=${entry.page}`})),
            ...(act.schedules ?? []).map(entry => ({...entry, id: `schedule-${entry.number}`,
                label: entry.heading, url: `${act.source}#page=${entry.page}`})),
        ];
        $('legalQuery').disabled = false;
        filterLegalEntries();
    } catch {
        if (select.value === id) {
            $('legalSearchStatus').textContent = 'The Act could not load. You can open it on India Code.';
        }
    }
}

$('legalEntries').addEventListener('change', showLegalEntry);
$('legalQuery').addEventListener('input', filterLegalEntries);
$('legalAct').addEventListener('change', () => {
    $('legalQuery').value = '';
    loadLegalAct();
});
$('openLegalLibrary').addEventListener('click', () => {
    $('legalLibraryDialog').showModal();
    loadLegalAct();
});

async function api(path, data = {}) {
    const guest = guestToken;
    if (!guest) throw new Error('Continue as a guest first.');
    if (path !== 'chat-handoff/plugin-status') refreshGuestTimer();
    const response = await fetch('/api/' + path, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({id: caseId, guest, live_consent: $('consent').checked, ...data}),
    });
    if (guest !== guestToken) throw new Error('Guest session ended.');
    if (response.status === 401) {
        finishGuest('Your session ended. Sign in or continue as a guest.');
        throw new Error('Guest session ended.');
    }
    if (!response.ok) {
        const error = await response.json();
        throw new Error(error.error || 'Request failed');
    }
    return response;
}
async function request(path, data) {
    const guest = guestToken;
    const result = await (await api(path, data)).json();
    if (guest !== guestToken) throw new Error('Guest session ended.');
    return result;
}
function unlockButtons() {
    lockedButtons.forEach(([button, disabled]) => button.disabled = disabled);
    lockedButtons = [];
    document.querySelectorAll('.step').forEach((button, i) => button.disabled = i > unlocked);
}
async function task(action) {
    if (busy || !guestToken) return;
    const guest = guestToken;
    busy = true;
    lockedButtons = [...document.querySelectorAll('button:not(#endGuest)')].map(button => [button, button.disabled]);
    lockedButtons.forEach(([button]) => button.disabled = true);
    notice('Working on your case…');
    try {
        await action();
        if (guest === guestToken) notice('');
    } catch (error) {
        if (guest === guestToken) notice(error.message);
    } finally {
        if (guest === guestToken) {
            busy = false;
            unlockButtons();
        }
    }
}
$('sessionToggle').onclick = () => {
    const toggle = $('sessionToggle');
    toggle.setAttribute('aria-expanded', String(toggle.getAttribute('aria-expanded') !== 'true'));
};

function show(stage) {
    if (stage === 3 && analysis && ($('procedureStage').value !== analysis.procedure.stage ||
            $('procedureDetails').value.trim() !== analysis.procedure.details)) {
        changeDraftStage();
        notice('Update the legal review to use your new stage in Drafts.');
        return;
    }
    $('sessionToggle').setAttribute('aria-expanded', 'false');
    document.querySelectorAll('.stage').forEach((section, index) => section.hidden = index !== stage);
    document.querySelectorAll('.step').forEach((button, index) => {
        button.classList.toggle('active', index === stage);
        button.classList.toggle('visited', index < stage);
        if (index === stage) button.setAttribute('aria-current', 'step');
        else button.removeAttribute('aria-current');
    });
    if (stage === 3) updateDraftRecommendation();
    window.scrollTo({top: 0, behavior: 'smooth'});
}
function list(items){return '<ul>'+items.map(x=>'<li>'+passageLinks(x)+'</li>').join('')+'</ul>';}

const calendarLabel = new Intl.DateTimeFormat('en-IN', {
    day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC',
});
function renderTimeline(events) {
    if (events.length <= 24) return renderEventRows(events, 0);
    const groups = [];
    for (const [index, event] of events.entries()) {
        const day = event.date || event.day || '';
        let group = groups.at(-1);
        if (!group || group.day !== day || group.events.length >= 24) {
            group = {day, start: index, events: []};
            groups.push(group);
        }
        group.events.push(event);
    }
    return groups.map((group, index) => {
        const first = group.events[0];
        const label = first.date ? calendarLabel.format(new Date(first.date + 'T00:00:00Z')) : first.day || 'Date not specified';
        const numbers = group.events.length === 1 ? `Event ${group.start + 1}` :
            `Events ${group.start + 1}–${group.start + group.events.length}`;
        return `<details class="scope" ${index === 0 ? 'open' : ''}><summary>${esc(label)} · ${numbers}</summary>
            ${renderEventRows(group.events, group.start, group.day)}</details>`;
    }).join('');
}

function renderEventRows(events, offset, groupedDay) {
    let previousDay = null;
    return events.map((event, index) => {
        const day = event.date ? calendarLabel.format(new Date(event.date + 'T00:00:00Z')) : event.day || 'Date not specified';
        const heading = groupedDay === undefined && day !== previousDay ? '<h4 class="timeline-day">' + esc(day) + '</h4>' : '';
        previousDay = day;
        const timing = esc(event.time || ('Event ' + (offset + index + 1)));
        const previous = events[index - 1];
        if (groupedDay !== undefined && previous && event.description === previous.description &&
                event.time === previous.time && event.basis === previous.basis) {
            return `<details><summary>Event ${offset + index + 1} repeats the preceding statement</summary>
                <p>${esc(event.description)}</p><small>${passageLinks(event.basis)}</small></details>`;
        }
        return heading + '<div class="event"><time>' + timing + '</time><div><p>' +
            esc(event.description) + '</p><small>' + passageLinks(event.basis) + '</small></div></div>';
    }).join('');
}
let insights = null;
let timelineChanges = null;
let reviewSnapshot = null;

function renderInsights() {
    const focus = insights?.follow_up;
    $('focusedFollowUp').hidden = !focus;
    $('focusedQuestion').textContent = focus?.question || '';
    $('focusedWhy').textContent = focus?.why || '';
    $('focusedAnswer').value = '';
    const map = insights?.fact_map;
    $('factMap').hidden = !map?.rows.some(row => row.materials.length);
    $('factMapContent').innerHTML = map ? `
        <p class="fine">Evidence links are suggestions for review. Check what each passage actually says.</p>
        ${map.rows.map(row => `<article class="fact-row">
            <h4>Event ${row.event} · ${esc(row.fact)}</h4>
            <p><strong>Reported source</strong> ${passageLinks(row.basis)}</p>
            ${row.materials.map(link => `<p><strong>${esc(link.label)}</strong> ${passageLinks(link.ref)}<br>
                <span class="fine">${esc(link.excerpt)}</span></p>`).join('')}
            ${row.related_notes.length ? '<p><strong>Related notes from your account</strong></p>' + list(row.related_notes) : ''}
            ${row.conflicts.length ? '<p><strong>Possible conflicting detail</strong></p>' + list(row.conflicts) : ''}
            <p class="fine">${esc(row.gap)}</p>
        </article>`).join('')}` : '';
}

function eventLine(event) {
    return [event.date || event.day, event.time, event.description, event.basis].filter(Boolean).join(' · ');
}

function timelineChangeLines(changes) {
    if (!changes) return [];
    const fields = {goal: 'Desired outcome', location: 'Location', evidence: 'Evidence notes', contradictions: 'Conflicting details'};
    return [
        ...(changes.order_changed ? ['The order of previously reported events changed.'] : []),
        ...changes.added.map(event => 'Added event: ' + eventLine(event)),
        ...changes.updated.map(pair => 'Updated event: ' + eventLine(pair.before) + ' → ' + eventLine(pair.after)),
        ...changes.removed.map(event => 'Removed from the revised timeline: ' + eventLine(event)),
        ...changes.changed_fields.map(field => fields[field] + ' updated.'),
        ...changes.added_pages.map(ref => 'Added evidence passage ' + ref),
        ...changes.removed_pages.map(ref => 'Removed evidence passage ' + ref),
        ...changes.changed_pages.map(ref => 'Replaced evidence passage ' + ref),
    ];
}

function reviewChangeLines(changes) {
    if (!changes) return [];
    return [
        ...(changes.stage_changed ? ['The reported case stage changed.'] : []),
        ...changes.law_changes.map(law => law.title + ': ' + law.before + ' → ' + law.after),
        ...changes.new_next_steps.map(step => 'New next step: ' + step),
        ...changes.removed_next_steps.map(step => 'Earlier next step removed: ' + step),
    ];
}

function checklistHTML(rows) {
    if (!rows?.length) return '';
    return '<section class="scope"><h3>What to keep for your case</h3>' +
        '<p>Use what you have. These records may help support your account. They are not all compulsory and do not guarantee an outcome. Check the filing requirements with the relevant authority.</p>' +
        rows.map((row, index) => '<details class="case-issue"' + (index === 0 ? ' open' : '') + '><summary>' + esc(row.title) +
            '</summary><p><strong>Check</strong> · ' + esc(row.fields) + '</p><p>' +
            esc(row.purpose) + '</p></details>').join('') + '</section>';
}

function renderRecord() {
    const facts = [
        '<div class="case-purpose"><svg class="icon" aria-hidden="true"><use href="#write"/></svg><div><h3>What you want</h3><p>' + esc(record.goal) + '</p></div></div>',
        '<h3>What happened</h3><p>' + esc(record.summary) + '</p>',
        record.next_step ? '<div class="scope"><h3>Suggested next step</h3><p>' + esc(record.next_step) + '</p></div>' : '',
        '<p><strong>Location:</strong> ' + esc(record.location) + '</p>',
        record.context?.length ? '<h3>Background</h3>' + list(record.context) : '',
        record.asked?.length ? '<h3>Your questions</h3>' + list(record.asked) : '',
        '<h3 class="timeline-title">Timeline <span class="pill">' + record.events.length +
            (record.events.length === 1 ? ' event' : ' events') + '</span></h3>' + renderTimeline(record.events),
        checklistHTML(insights?.document_checklist),
    ];
    if (!insights?.follow_up && record.questions.length && !insights?.seen_questions?.length) {
        facts.push('<details><summary>Open questions from intake</summary>' + list(record.questions) + '</details>');
    }
    if (record.contradictions.length) facts.push('<h3>Conflicting details</h3>' + list(record.contradictions));
    $('caseContent').innerHTML = facts.join('');
    $('timelineChanges').innerHTML = timelineChanges ?
        '<details class="scope" open><summary>What changed in your timeline</summary>' +
        list(timelineChangeLines(timelineChanges).length ? timelineChangeLines(timelineChanges) :
            ['No changes were detected in the events or evidence list.']) + '</details>' : '';
    renderInsights();
    $('recordEditor').value = JSON.stringify(record, null, 2);
    $('confirmed').checked = false;
    $('caseReview').hidden = false;
}
function courtGuidanceText({suggestions, route}) {
    const decisions = suggestions.map(item => [
        `${item.purpose} · ${item.title}`, `${item.court} · ${item.date} · ${item.reference}`,
        item.takeaway, item.connection, item.difference, item.preparation, item.url,
    ].join('\n'));
    if (route) decisions.push([route.title, route.details, route.url].join('\n'));
    return decisions.join('\n\n');
}

function renderCourtGuidance(guidance) {
    const section = $('courtGuidance');
    section.hidden = !guidance;
    section.replaceChildren();
    if (!guidance) return;
    const {suggestions, route} = guidance;
    const cards = suggestions.map((item, index) => `
        <details class="card court-decision" ${index === 0 ? 'open' : ''}>
          <summary><strong>${esc(item.title)}</strong>
            <span class="fine">${esc(item.purpose)} · ${esc(item.court)} · ${esc(item.date)}</span>
          </summary>
          <p class="fine">${esc(item.reference)}</p>
          <dl>
            <dt>What the court decided</dt><dd>${esc(item.takeaway)}</dd>
            <dt>Why it came up for your case</dt><dd>${esc(item.connection)}</dd>
            <dt>What to check before relying on it</dt><dd>${esc(item.difference)}</dd>
            <dt>What you can prepare</dt><dd>${esc(item.preparation)}</dd>
          </dl>
          ${officialLink(item.url, 'Read the official judgment or order ↗')}
        </details>`).join('');
    section.innerHTML = `
      <h3 id="courtGuidanceHeading">Court decisions to compare</h3>
      <p class="fine">Suggestions from a selected library of Indian court decisions. Check the facts, current law and later rulings before citing a decision.</p>
      ${cards || '<p>No reviewed decision in this library matched the details supplied so far.</p>'}
      ${route ? `<div class="court-route">
        <h4>Reporting or filing under current law</h4>
        <p><strong>${esc(route.title)}</strong></p><p>${esc(route.details)}</p>
        ${officialLink(route.url, 'Read the official provision ↗')}
      </div>` : ''}`;
}

function evidencePlanText(plan) {
    return [plan.heading, plan.safety, ...(plan.scene_points || []), ...plan.prompts, ...plan.suggestions.map(row =>
        [row.title, row.look_for, row.why, row.action].join('\n'))].filter(Boolean).join('\n\n');
}

function renderEvidencePlan(plan) {
    const section = $('evidencePlan');
    if (!plan) {
        section.hidden = true;
        section.replaceChildren();
        return;
    }
    section.innerHTML = `
        <h2>${esc(plan.heading)}</h2>
        <p>Use the checks that fit your account. Record what you observed and what is still uncertain.</p>
        ${plan.safety ? `<p class="scene-safety">${esc(plan.safety)}</p>` : ''}
        <details>
            <summary>${plan.scene ? 'Questions about the scene' : 'Questions to clarify'}</summary>
            ${plan.scene_points?.length ? '<h3>From your timeline</h3>' + list(plan.scene_points) : ''}
            ${list(plan.prompts)}
        </details>
        <div class="evidence-checks">
          ${plan.suggestions.map(row => `
            <details>
                <summary>${esc(row.title)}</summary>
                <dl>
                    <dt>What to look for</dt><dd>${esc(row.look_for)}</dd>
                    <dt>Why it matters</dt><dd>${esc(row.why)}</dd>
                    <dt>What you can do safely</dt><dd>${esc(row.action)}</dd>
                </dl>
            </details>`).join('')}
        </div>`;
    section.hidden = false;
}

function consumerCaseCard(plan) {
    const provisions = paths => paths.map(path => {
        const source = plan.sections[path];
        return `<a href="${esc(source.url)}" target="_blank" rel="noopener noreferrer">${esc(source.section)}</a>`;
    }).join(' · ');
    const issues = plan.issues.map(issue => {
        const facts = issue.events.map(i => {
            const event = record.events[i - 1];
            return [`E${i}`, event.date || event.day, event.time, event.description].filter(Boolean).join(' · ');
        });
        const notes = issue.notes.map(i => `N${i} · ${record.evidence[i - 1]}`);
        const pages = issue.pages.map(page => `${page.ref} · ${page.label} · ${page.excerpt}`);
        return `<details class="case-issue">
            <summary>${esc(issue.title)} <span class="${issue.status === 'Evidence gap' || issue.conflicts.length ? 'needs-check' : 'reported'}">${esc(issue.status)}</span></summary>
            <p><strong>${esc(issue.question)}</strong></p>
            ${facts.length ? list(facts) : issue.contextual ? '' : '<p>Transaction details still needed.</p>'}
            ${issue.contextual ? '<h4>Reported background</h4>' + list(record.context || []) : ''}
            ${notes.length ? '<h4>Reported evidence</h4>' + list(notes) : ''}
            ${pages.length ? '<h4>Possible document matches</h4>' + list(pages) : ''}
            ${issue.conflicts.length ? '<h4>Check both accounts</h4>' + list(issue.conflicts) : ''}
            <p>${esc(issue.action)}</p><p>${provisions(issue.sections)}</p>
        </details>`;
    }).join('');
    const procedure = plan.edges.filter(edge => edge[0] === 'procedure').map(edge => edge[2]);
    return `<article class="card consumer-plan"><h2>Your consumer case</h2>
        <p><strong>What you want</strong> · ${esc(plan.goal)}</p>
        <p><strong>Roles to verify</strong> · ${esc(plan.parties.join(' · ') || 'Identify the supplier from the transaction record.')}</p>
        <div class="scope"><h3>What to do first</h3><p>${esc(plan.steps[0])}</p></div>
        ${plan.flags.length ? '<h3>Check before proceeding</h3>' + list(plan.flags) : ''}
        <h3>Case map and evidence</h3>
        <p class="fine">Open each issue to trace the events, evidence and gaps. Document matches are unverified. Section links open the Consumer Protection Act, 2019 for review.</p>
        ${issues}
        ${plan.steps.length > 1 ? '<h3>What comes next</h3>' + list(plan.steps.slice(1)) : ''}
        ${procedure.length ? '<p>Procedure · ' + provisions(procedure) + '</p>' : ''}
        ${plan.can_start ?
            '<p><a href="https://consumerhelpline.gov.in/" target="_blank" rel="noopener noreferrer">National Consumer Helpline</a> · <a href="https://e-jagriti.gov.in/help-docs/cc" target="_blank" rel="noopener noreferrer">Filing guide</a></p>' : ''}
    </article>`;
}

function hypothesisPanel(report) {
    if (!report?.items?.length) return '';
    const rows = report.items.map((item, index) => {
        const facts = item.events.map(n => record.events[n - 1]).filter(Boolean);
        const sources = item.sources.map((s, i) =>
            `<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">(${i+1}) ${esc(s.title)} · ${esc(s.section)}</a>`);
        return `<details class="argument" ${index === 0 ? 'open' : ''}>
            <summary>${esc(item.title)}</summary>
            ${item.key === 'conflict' ? list(report.conflicts) : ''}
            <div class="argument-pair">
              <div><h4>Possible argument</h4><p>${esc(item.argument)}</p></div>
              <div><h4>What could weaken it</h4><p>${esc(item.objection)}</p></div>
            </div>
            <p><strong>What to check</strong> · ${esc(item.check)}</p>
            ${facts.length ? '<details><summary>Related events (' + facts.length + ')</summary>' +
                list(facts.map(eventLine)) + '</details>' : ''}
            ${sources.length ? '<div class="argument-sources">' + sources.join(' ') + '</div>' : '<p class="fine">Factual check only. No legal provision is asserted.</p>'}
        </details>`;
    }).join('');
    return `<article class="card arguments"><h2>Arguments to test</h2>
        <p>These are possibilities to investigate. Check both sides against the original records before relying on a point.</p>
        ${report.historical ? '<p class="scope">An earlier event requires a check of which consumer law applied at the time.</p>' : ''}
        ${report.unknown_dates ? '<p class="scope">Some dates are missing. Confirm them before relying on a provision or deadline.</p>' : ''}
        ${rows}</article>`;
}

function renderAnalysis() {
    const cards = [`<article class="card"><h2>Case overview</h2><p>${passageLinks(analysis.overview)}</p></article>`];
    if (analysis.consumer_case) cards.unshift(consumerCaseCard(analysis.consumer_case));
    if (analysis.hypotheses?.items?.length) {
        cards.splice(analysis.consumer_case ? 1 : 0, 0, '<article class="card"><h2>Arguments to test</h2><p>' +
            esc(analysis.hypotheses.items[0].title) + '</p><button type="button" class="secondary" id="testArguments">Compare both sides →</button></article>');
    }
    const indexedLaws = analysis.laws.map((law, index) => ({law, number: index + 1}));
    const groups = [
        ['supported', 'Possible starting points'],
        ['conditional', 'Provisions to revisit as facts develop'],
        ['unsupported', 'Less likely on current facts'],
    ];
    for (const [support, heading] of groups) {
        const laws = indexedLaws.filter(item => item.law.support === support);
        if (!laws.length) continue;
        cards.push(`<h2 class="group-title">${esc(heading)}</h2>`);
        for (const {law, number} of laws) {
            const source = sourceList.find(entry => entry.id === law.source_id);
            const distinctUse = law.when_to_use && law.when_to_use !== law.connection;
            const specificIssue = law.issue && law.issue !== 'Which legal requirements match the reported events?';
            cards.push(`<article class="card">
                ${law.case_stage === 'follow_up' ? '<div class="status">Possible follow-up</div>' : ''}
                <div class="law-title">
                    <h2>${esc(source.title)} · ${esc(source.section)}</h2>
                    <button class="citation" data-source="${esc(source.id)}" data-number="${number}" aria-label="Open citation ${number}">(${number})</button>
                </div>
                ${specificIssue ? `<p><strong>${esc(law.issue)}</strong></p>` : ''}
                <p>${esc(law.explanation)}</p>
                <dl>
                    ${distinctUse ? `<dt>When it may apply</dt><dd>${esc(law.when_to_use)}</dd>` : ''}
                    <dt>How it connects to your account</dt><dd>${passageLinks(law.connection)}</dd>
                    <dt>What to clarify</dt><dd>${esc(law.missing)}</dd>
                    <dt>When it may not fit</dt><dd>${esc(law.objection)}</dd>
                </dl>
                ${consumerLinks[source.id]?.length ? `<details><summary>Read the full provision and connected sections</summary>
                    ${consumerLinks[source.id].map((entry, index) => `<p><button class="quiet" type="button"
                       data-related="${esc(source.id)}" data-entry="${index}">${esc(entry.section)} · ${esc(entry.heading)}</button>
                       <br><small>${esc(entry.relation)}</small></p>`).join('')}</details>` : ''}
            </article>`);
        }
    }
    cards.push(`<article class="card">
        <h2>Next steps</h2>${list(analysis.next_steps)}
        <p class="fine">Your account and supporting material have not been independently verified.</p>
        <details><summary>Limits of this review</summary>${list(analysis.limits)}</details>
    </article>`);
    $('legalContent').innerHTML = cards.join('');
    if ($('testArguments')) $('testArguments').onclick = () => show(2);
    const changes = reviewChangeLines(analysis.changes);
    $('reviewChanges').innerHTML = analysis.changes ? `
        <details class="scope" open>
          <summary>What changed since the last review</summary>
          ${changes.length ? list(changes) : '<p>The suggested provisions and next steps stayed the same.</p>'}
          <p class="fine">${analysis.changes.revised_inputs.length ?
              'This review used ' + esc(analysis.changes.revised_inputs.join(', ')) + '.' :
              'This comparison shows differences between the two reviews.'}</p>
        </details>` : '';
    if (analysis.evidence_plan) renderEvidencePlan(analysis.evidence_plan);
    renderCourtGuidance(analysis.court_guidance);
    const practice = analysis.scenarios.length ? analysis.scenarios.map(scenario => `
        <article class="card">
            <h2>${esc(scenario.question)}</h2>
            <p>${esc(scenario.effect)}</p>
            <p><strong>How to prepare</strong><br>${esc(scenario.preparation)}</p>
        </article>`).join('') : '<div class="card"><p>No case-specific practice questions are available for this review.</p></div>';
    $('scenarioContent').innerHTML = hypothesisPanel(analysis.hypotheses) + practice;
    $('demand').value = record.goal;
}
function citation(id, number) {
    const source = sourceList.find(item => item.id === id);
    const law = analysis.laws.find(item => item.source_id === id);
    if (!source || !law) return;
    const distinctUse = law.when_to_use && law.when_to_use !== law.connection;
    $('citationContent').innerHTML = `
        <div class="eyebrow">Source (${esc(number)})</div>
        <h2>${esc(source.title)} · ${esc(source.section)}</h2>
        <p>${esc(law.explanation)}</p>
        ${distinctUse ? `<p><strong>When it may apply</strong><br>${esc(law.when_to_use)}</p>` : ''}
        <p><strong>How it connects to your account</strong><br>${passageLinks(law.connection)}</p>
        ${source.elements?.length ? '<h3>Conditions to check</h3>' + list(source.elements) : ''}
        ${law.source_check ? `<details>
            <summary>How this source was checked</summary>
            <p>${esc(law.source_check.status)}.</p>
            ${law.source_check.scope?.length ? list(law.source_check.scope) : ''}
            ${law.source_check.passages.map(pair =>
                `${pair.partial ? '' : '<p>' + esc(pair.claim) + '</p>'}<blockquote>${esc(pair.quote)}${pair.partial ? ' …' : ''}</blockquote>`).join('')}
        </details>` : ''}
        <h3>Original statutory excerpt</h3>
        <pre class="source-text">${esc(source.text)}</pre>
        ${officialLink(source.url, 'Open official legislation ↗')}
        ${judgmentExamples(source.examples)}
        <details>
            <summary>Source details</summary>
            <p>${esc(source.status)}</p>
            <p>${esc(source.version)}</p>
            <p>Excerpt checked ${esc(source.verified_on)}</p>
        </details>`;
    $('citationDialog').showModal();
}
document.querySelectorAll('.step').forEach((b,i)=>b.onclick=()=>show(i));
$('sample').onclick=()=>{demo=true;$('story').value=config.sample;$('language').value='English';$('mode').textContent='Scripted sample · no AI call';notice('This is a fictional, scripted demonstration. Edit the story to leave sample mode.');};
function dirty(){demo=false;unlocked=0;document.querySelectorAll('.step').forEach((b,i)=>b.disabled=i>0);$('caseReview').hidden=true;$('documentOutput').hidden=true;$('mode').textContent=config?.live?'Live AI configured':'Offline extraction';}
$('story').addEventListener('input',dirty);$('language').addEventListener('change',dirty);
async function submitCaseUpdate(update, focus) {
    if (!update) throw new Error('Add a correction or update first.');
    const result = await request('follow-up', {story: update, documents: selectedPages(),
        question_key: focus?.key});
    rememberDraft();
    if (focus) remember('Case Companion', 'Follow-up question', focus.question);
    remember('You', 'Case update', update);
    record = result.record;
    insights = result.insights;
    timelineChanges = result.changes;
    const summary = timelineChangeLines(timelineChanges);
    if (summary.length) remember('Case Companion', 'Timeline changes', summary.join('\n'));
    remember('Case Companion', 'Revised timeline', recordText(record));
    demo = false;
    unlocked = 0;
    resetAnalysis();
    if (!focus) $('clarification').value = '';
    $('mode').textContent = result.mode;
    renderRecord();
}
$('clarify').onclick = () => task(() => submitCaseUpdate($('clarification').value.trim()));
$('answerFocus').onclick = () => task(() => submitCaseUpdate($('focusedAnswer').value.trim(), insights?.follow_up));
$('skipFocus').onclick = () => task(async () => {
    const focus = insights?.follow_up;
    if (!focus) return;
    const result = await request('skip-question', {key: focus.key});
    insights = result.insights;
    renderInsights();
});
$('intake').onclick = () => task(async () => {
    if (!$('story').value.trim()) throw new Error('Enter what happened first.');
    if (pluginRun) throw new Error('Cancel the current share before starting another timeline.');
    $('pluginStatus').textContent = '';
    if (!demo && config?.chat_plugin) {
        const response = await fetch('/api/config', {cache: 'no-store'});
        if (response.ok && (await response.json()).browser_linked &&
            window.confirm('Share your full story with your linked ChatGPT for 10 minutes? You will need to ask ChatGPT to organise it. Choose Cancel to use the built-in organiser without sharing.')) {
            return shareLinkedStory();
        }
    }
    const result=await request('intake',{story:$('story').value,language:$('language').value,demo,documents:[]});clearPDFs();if (!caseId) { $('procedureStage').value='unknown'; $('procedureDetails').value=''; updateProcedureQuestion(); } caseId=result.id;record=result.record;insights=result.insights;timelineChanges=null;reviewSnapshot=null;rememberDraft();remember('You', 'What happened', $('story').value);remember('Case Companion', 'Case summary and timeline', recordText(record));resetAnalysis();unlocked=0;$('mode').textContent=result.mode;$('documentOutput').hidden=true;renderRecord();$('caseReview').scrollIntoView({behavior:'smooth'});});

function shareInput() {
    return {story: $('story').value,
        language: $('language').value, documents: []};
}

function loadPluginDraft(result, input) {
    clearCaseScreen();
    caseId = result.id;
    record = result.record;
    insights = result.insights;
    $('story').value = input.story;
    $('language').value = result.language;
    restorePassages(result.documents);
    remember('You', 'What happened', $('story').value);
    remember('ChatGPT', 'Draft timeline', recordText(record));
    $('mode').textContent = 'ChatGPT timeline';
    renderRecord();
    $('caseReview').scrollIntoView({behavior:'smooth'});
}

function clearPluginPanel() {
    clearTimeout(pluginTimer);
    pluginRun = null;
    $('pluginStatus').textContent = '';
    $('cancelPlugin').hidden = true;
}

function samePluginInput(run) {
    return run.caseId === caseId && run.record === record &&
        run.editorText === $('recordEditor').value &&
        JSON.stringify(run.input) === JSON.stringify(shareInput());
}

async function checkPluginDraft(run) {
    if (run !== pluginRun || run.guest !== guestToken) return;
    try {
        const {status} = await request('chat-handoff/plugin-status');
        if (run !== pluginRun || run.guest !== guestToken) return;
        if (status === 'closed') {
            clearPluginPanel();
            $('pluginStatus').textContent = 'The share ended. Share the story again to start a new draft.';
            return;
        }
        if (status === 'ready' && !busy) {
            if (!samePluginInput(run)) {
                $('pluginStatus').textContent = 'Your case changed. Share the updated story to get a fresh draft.';
                return;
            }
            await task(async () => {
                const fields = [...document.querySelectorAll('input, select, textarea')]
                    .map(field => [field, field.disabled]);
                fields.forEach(([field]) => field.disabled = true);
                try {
                    const draft = await request('chat-handoff/receive');
                    if (!draft.pending) loadPluginDraft(draft, run.input);
                } finally {
                    fields.forEach(([field, disabled]) => field.disabled = disabled);
                }
            });
        }
    } catch {
        if (run === pluginRun) $('pluginStatus').textContent = 'Waiting to reconnect and check for the draft…';
    }
    if (run === pluginRun && Date.now() < run.expires) {
        pluginTimer = setTimeout(() => checkPluginDraft(run), 3000);
    } else if (run === pluginRun) {
        clearPluginPanel();
        $('pluginStatus').textContent = 'The share expired. Share the story again to start a new draft.';
    }
}

async function shareLinkedStory() {
    const input = shareInput();
    if (!input.story.trim()) throw new Error('Enter what happened before sharing your story.');
    const run = {input, caseId, record, editorText: $('recordEditor').value, guest: guestToken};
    const {expires_in} = await request('chat-handoff/plugin-share', input);
    clearPluginPanel();
    run.expires = Date.now() + expires_in * 1000;
    pluginRun = run;
    $('cancelPlugin').hidden = false;
    $('pluginStatus').textContent = 'In ChatGPT, select Case Companion and say “Organise my shared case”. Leave this tab open for the draft.';
    pluginTimer = setTimeout(() => checkPluginDraft(run), 3000);
}

$('cancelPlugin').onclick = () => task(async () => {
    await request('chat-handoff/cancel');
    clearPluginPanel();
});

const stageQuestions = {
    unknown: 'Has anyone filed a complaint or received an official document?',
    starting: 'What decision or outcome do you need help with first?',
    reported: 'Where and when did you file or report it? What status were you given?',
    notice: 'When did you receive it, what does it ask for, and what date is shown?',
    hearing: 'When is the hearing and what issue is listed?',
    decision: 'When did you receive the decision, what did it direct, and what part concerns you?',
};
function updateProcedureQuestion() {
    $('procedureLabel').textContent = stageQuestions[$('procedureStage').value];
}
$('procedureStage').onchange = updateProcedureQuestion;
updateProcedureQuestion();

function resetAnalysis() {
    analysis = null;
    sourceList = [];
    questionSources = [];
    consumerLinks = {};
    $('runLegalReview').textContent = 'Explore relevant laws →';
    renderEvidencePlan(null);
    renderCourtGuidance(null);
    for (const id of ['legalContent', 'scenarioContent', 'practiceFeedback', 'reviewChanges', 'legalQuestionAnswer']) {
        $(id).replaceChildren();
    }
    for (const id of ['toScenarios', 'practiceForm', 'documentOutput']) {
        $(id).hidden = true;
    }
    $('practiceAnswer').value = '';
    $('legalQuestion').value = '';
    $('draftText').value = '';
}

$('confirm').onclick = () => task(async () => {
    if (!$('confirmed').checked) throw new Error('Check the confirmation box after reviewing your account.');
    let edited;
    try {
        edited = JSON.parse($('recordEditor').value);
    } catch {
        throw new Error('Correct the structured case JSON before confirming.');
    }
    const confirmed = await request('confirm', {record: edited});
    rememberDraft();
    record = confirmed.record;
    insights = confirmed.insights;
    renderRecord();
    $('confirmed').checked = true;
    remember('You', 'Confirmed account', recordText(record));
    demo = confirmed.demo;
    resetAnalysis();
    renderCourtGuidance(confirmed.court_guidance);
    if (confirmed.court_guidance) {
        const decisions = courtGuidanceText(confirmed.court_guidance);
        if (decisions) remember('Case Companion', 'Court decisions and filing guidance', decisions);
    }
    if (confirmed.evidence_plan) {
        renderEvidencePlan(confirmed.evidence_plan);
        remember('Case Companion', confirmed.evidence_plan.heading, evidencePlanText(confirmed.evidence_plan));
    }
    unlocked = 1;
    show(1);
    if (config?.accounts === false) {
        await runLegalReview(false);
    }
});

async function runLegalReview(scrollToResults = true) {
    const result = await request('analyse', {
        stage: $('procedureStage').value,
        details: $('procedureDetails').value,
    });
    reviewSnapshot = result.review_snapshot;
    rememberDraft();
    remember('You', 'Latest procedural step', [stageQuestions[$('procedureStage').value], $('procedureDetails').value].filter(Boolean).join('\n'));
    remember('Case Companion', 'Legal analysis and scenarios', analysisText(result));
    const draftInputs = Object.fromEntries(['demand', 'reference'].map(id => [id, $(id).value]));
    const hadAnalysis = Boolean(analysis);
    const oldStep = analysis?.procedure;
    if (oldStep?.stage !== result.analysis.procedure.stage || oldStep?.details !== result.analysis.procedure.details) {
        $('formatFields').replaceChildren();
        $('filingRoute').replaceChildren();
        delete $('kind').dataset.manual;
        if (oldStep && oldStep.stage !== result.analysis.procedure.stage) {
            for (const id of ['recipient', 'reference', 'subject', 'enclosures']) $(id).value = '';
            draftInputs.reference = '';
            draftInputs.demand = record.goal;
        }
    }
    resetAnalysis();
    analysis = result.analysis;
    sourceList = result.sources;
    consumerLinks = result.consumer_links || {};
    renderAnalysis();
    if (hadAnalysis) {
        for (const [id, value] of Object.entries(draftInputs)) $(id).value = value;
    }
    const guidance = document.createElement('div');
    guidance.className = 'card';
    guidance.innerHTML = `<h2>Next step for your stage</h2><p><strong>${esc(analysis.procedure.label)}</strong></p><p>${esc(analysis.procedure.guidance)}</p>`;
    if (analysis.consumer_case) $('legalContent').firstElementChild.after(guidance);
    else $('legalContent').prepend(guidance);
    $('practiceScenario').innerHTML = analysis.scenarios.map((scenario, index) =>
        `<option value="${index}">${esc(scenario.question)}</option>`).join('');
    $('practiceForm').hidden = !analysis.scenarios.length;
    $('toScenarios').hidden = false;
    $('runLegalReview').textContent = 'Update legal review →';
    unlocked = 3;
    if (scrollToResults) guidance.scrollIntoView({behavior: 'smooth'});
}

$('legalForm').onsubmit = event => {
    event.preventDefault();
    task(() => runLegalReview());
};

$('legalQuestionForm').onsubmit = event => {
    event.preventDefault();
    task(async () => {
        const question = $('legalQuestion').value.trim();
        $('legalQuestionAnswer').replaceChildren();
        questionSources = [];
        const answer = await request('legal-question', {question});
        remember('You', 'Legal question', question);
        remember('Case Companion', 'Answer from the legal library', [answer.answer, ...answer.sources.map((source, index) =>
            `(${index + 1}) ${source.title}, ${source.section}. ${source.url}`)].join('\n\n'));
        if ($('legalQuestion').value.trim() !== question) return;
        questionSources = answer.sources;
        $('legalQuestionAnswer').innerHTML = `<p>${esc(answer.answer)}</p>
            ${questionSources.map((source, index) => `<p><button type="button" class="citation" data-question-source="${index}"
            aria-label="Open citation ${index + 1}">(${index + 1})</button> ${esc(source.title)} · ${esc(source.section)}
            ${source.relation ? `<br><small>${esc(source.relation)} · ${esc(source.heading)}</small>` : ''}</p>`).join('')}`;
    });
};
$('legalQuestionAnswer').onclick = event => {
    const button = event.target.closest('[data-question-source]');
    if (!button) return;
    const index = Number(button.dataset.questionSource);
    const source = questionSources[index];
    showLegalCitation(source, index);
};
function showLegalCitation(source, index) {
    if (!source) return;
    const amendment = source.amendment;
    $('citationContent').innerHTML = `
        <div class="eyebrow">Source (${index + 1})</div>
        <h2>${esc(source.title)} · ${esc(source.section)}</h2>
        <h3>${esc(source.heading)}</h3>
        <p class="fine">${esc(source.edition)}</p>
        ${amendment ? `<p>Text as amended from ${esc(amendment.effective_from)}.
          ${officialLink(amendment.source, 'Amendment ↗')} · ${officialLink(amendment.commencement, 'Commencement ↗')}</p>` : ''}
        ${source.focus ? `<p>Matching clause</p><pre class="source-text">${esc(source.focus)}</pre><h3>Parent provision</h3>` : ''}
        <pre class="source-text">${esc(source.quote)}</pre>
        ${officialLink(source.url, 'Open official source ↗')}`;
    $('citationDialog').showModal();
};

$('practiceScenario').onchange = () => {
    $('practiceAnswer').value = '';
    $('practiceFeedback').replaceChildren();
};
$('practiceAnswer').oninput = () => $('practiceFeedback').replaceChildren();
$('practiceForm').onsubmit = event => {
    event.preventDefault();
    task(async () => {
        const scenario = $('practiceScenario').value;
        const answer = $('practiceAnswer').value;
        const question = $('practiceScenario').selectedOptions[0]?.textContent || '';
        const result = await request('rehearse', {scenario: Number(scenario), answer});
        remember('You', 'Practice answer', [question, answer].filter(Boolean).join('\n\n'));
        remember('Case Companion', 'Practice feedback', result.feedback + '\n\n' + result.suggestion);
        if (scenario !== $('practiceScenario').value || answer !== $('practiceAnswer').value) return;
        $('practiceFeedback').innerHTML = `<h3>${esc(result.mode)}</h3><p>${esc(result.feedback)}</p><p><strong>Suggested wording or structure</strong><br>${esc(result.suggestion)}</p>`;
    });
};
$('legalContent').onclick = event => {
    const related = event.target.closest('[data-related]');
    if (related) {
        const index = Number(related.dataset.entry);
        showLegalCitation(consumerLinks[related.dataset.related]?.[index], index);
        return;
    }
    const button = event.target.closest('[data-source]');
    if (button) citation(button.dataset.source, button.dataset.number);
};
$('closeCitation').onclick=()=>$('citationDialog').close();
$('citationDialog').onclick=e=>{if(e.target===$('citationDialog'))$('citationDialog').close();};
$('toScenarios').onclick=()=>show(2);$('toDocuments').onclick=()=>show(3);
const draftFields = ['kind', 'sender', 'recipient', 'subject', 'reference', 'facts', 'demand', 'enclosures'];

function changeDraftStage() {
    show(1);
    $('procedureStage').closest('details').open = true;
    $('procedureStage').focus();
    $('procedureStage').scrollIntoView({block: 'center'});
}
$('changeDraftStage').onclick = changeDraftStage;

function updateDraftRecommendation() {
    const suggestion = $('draftRecommendation');
    suggestion.hidden = !analysis || !record;
    if (suggestion.hidden) return;
    const procedure = analysis.procedure;
    const choices = analysis.draft_choices || ['Case brief'];
    const picker = $('kind');
    const changed = picker.dataset.stage !== procedure.stage;
    const route = $('filingRoute');
    const formats = Object.entries(config.document_formats);
    const eligible = formats.filter(([, spec]) => spec.stages?.includes(procedure.stage));
    const routes = [...new Set(eligible.flatMap(([, spec]) => spec.routes))];
    $('routeBox').hidden = !routes.length;
    const oldRoute = changed ? '' : route.value;
    route.replaceChildren(new Option('Unsure or other proceeding', ''), ...routes.map(name => new Option(name, name)));
    route.value = routes.includes(oldRoute) ? oldRoute : '';
    const formal = eligible.filter(([, spec]) => spec.routes.includes(route.value)).map(([name]) => name);
    const selected = !changed && picker.dataset.manual ? picker.value :
        formal.length === 1 ? formal[0] : choices[0];
    const group = (label, names) => {
        const el = document.createElement('optgroup');
        el.label = label;
        el.append(...names.map(name => new Option(name, name)));
        return el;
    };
    picker.replaceChildren(...(formal.length ? [group('Formal pleadings for this proceeding', formal)] : []),
        group('For this stage', choices),
        group('Other formats • check the stage before using', formats.filter(([name, spec]) => !spec.routes && !choices.includes(name)).map(([name]) => name)));
    picker.value = selected;
    if (changed) {
        delete picker.dataset.manual;
        picker.dataset.stage = procedure.stage;
    }
    suggestion.textContent = procedure.stage === 'unknown'
        ? 'Stage unconfirmed. Choose your latest step to get a filing-specific draft.'
        : procedure.label + ' · Choose your next action. ' + procedure.guidance;
    renderDraftFields();
    const timeline = draftTimeline();
    if ((!$('facts').value || $('facts').value === previousTimeline) && timeline.length <= 26000) {
        $('facts').value = timeline;
        previousTimeline = timeline;
    }
}

function renderDraftFields() {
    const spec = config?.document_formats?.[$('kind').value];
    if (!spec) return;
    const kind = $('kind').value;
    const suggested = {
        'Report status request': 'Please acknowledge my report, provide its current status and identify any further information required from me.',
        'Supplement to existing report': 'Please acknowledge this update and let me know how it can be placed on the existing record.',
        'Notice response for review': '',
        'Hearing submissions for review': '',
        'Order compliance request': '',
    };
    if (record && ($('demand').value === record.goal || $('demand').value === previousDemand)) {
        previousDemand = spec.routes ? '' : suggested[kind] ?? record.goal;
        $('demand').value = previousDemand;
    }
    $('consumerPreparation').hidden = $('kind').value !== 'Consumer commission complaint';
    $('routeCheckBox').hidden = !spec.check;
    $('routeCheckText').textContent = spec.check || '';
    $('routeCheck').checked = false;
    $('senderLabel').textContent = spec.parties[0];
    $('recipientLabel').textContent = spec.parties[1];
    $('demandLabel').textContent = spec.action;
    $('formatHelp').innerHTML = esc(spec.help) + (spec.source ? ' ' + officialLink(spec.source, 'Official guidance ↗') : '');
    if (spec.routes) {
        if (spec.guide) $('formatHelp').innerHTML += ' · ' + officialLink(spec.guide, 'Filing guide ↗');
        $('formatHelp').append(' Check local forms, dates, fees and any separate affidavit with an advocate. This draft does not file anything.');
    }
    const current = Object.fromEntries([...$('formatFields').querySelectorAll('textarea')].map(field => [field.name, field.value]));
    const fields = spec.layout ? {latest: 'Latest reported step • edit before including', ...spec.fields} : spec.fields;
    if (spec.target) fields.forum = spec.target + ' • enter bench and location only';
    $('formatFields').innerHTML = Object.entries(fields).map(([key, label]) => `
        <label for="document-${esc(key)}">${esc(label)}</label>
        <textarea name="${esc(key)}" id="document-${esc(key)}" autocomplete="off" rows="2" maxlength="3000"></textarea>`).join('');
    for (const field of $('formatFields').querySelectorAll('textarea')) field.value = current[field.name] ?? (field.name === 'latest' ? analysis?.procedure?.details || '' : '');
}

let previousTimeline = '';
let previousDemand = '';
$('filingRoute').onchange = () => {
    $('documentOutput').hidden = true;
    $('formatFields').replaceChildren();
    delete $('kind').dataset.manual;
    updateDraftRecommendation();
    const formal = $('kind').querySelector('optgroup[label^="Formal"]');
    if (formal?.children.length === 1) {
        $('draftRecommendation').textContent = 'Review the selected pleading and confirm the legal route before drafting.';
    } else if (formal) {
        $('draftRecommendation').textContent = 'Choose the formal pleading that matches your next action. If unsure, keep the review option.';
    }
    $('kind').focus();
};
$('kind').onchange = () => {
    $('kind').dataset.manual = 'yes';
    $('documentOutput').hidden = true;
    renderDraftFields();
};
$('routeCheck').onchange = () => {
    if (!$('routeCheck').checked) $('documentOutput').hidden = true;
};
function draftTimeline() {
    return record.events.map(event => {
        const mark = [event.date ? calendarLabel.format(new Date(event.date + 'T00:00:00Z')) : event.day, event.time].filter(Boolean).join(', ');
        return (mark ? mark + ' — ' : '') + event.description.replace(/\s+/g, ' ').trim();
    }).join('\n');
}
$('copyDraftTimeline').onclick = () => task(async () => {
    if (!record) return;
    const timeline = draftTimeline();
    const current = $('facts').value.trim();
    const combined = current.includes(timeline) ? current : [current, timeline].filter(Boolean).join('\n');
    if (combined.length > 26000) throw new Error('The timeline exceeds the draft limit. Enter the relevant facts manually.');
    $('facts').value = combined;
    $('facts').focus();
});
$('draft').onclick = () => task(async () => {
    rememberDraft();
    const options = Object.fromEntries(draftFields.map(key => [key, $(key).value]));
    options.route = $('filingRoute').value;
    if ($('routeCheck').checked) options.checked_route = config.document_formats[options.kind].check;
    for (const field of $('formatFields').querySelectorAll('textarea')) options[field.name] = field.value;
    const result = await request('draft', {options});
    $('draftText').value = result.draft;
    rememberDraft();
    $('documentOutput').hidden = false;
});
function download(blob,name){const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);}
$('export').onclick=()=>task(async()=>{let template=null;const f=$('template').files[0];if(f){if(f.size>1000000)throw new Error('Template must be smaller than 1 MB.');const bytes=new Uint8Array(await f.arrayBuffer());let binary='';for(const byte of bytes)binary+=String.fromCharCode(byte);template=btoa(binary);}const guest = guestToken;const response=await api('export',{text:$('draftText').value,font:$('font').value,size:Number($('size').value),template});const blob = await response.blob();if (guest === guestToken) download(blob,'case-draft.docx');});
$('print').onclick = () => {
    const area = $('printArea');
    area.replaceChildren(...$('draftText').value.split('\n\n').map((text, index) => {
        const paragraph = document.createElement('p');
        paragraph.textContent = text;
        const caption = text.startsWith('BEFORE ') || text === 'VERSUS' || text.startsWith('CONSUMER COMPLAINT UNDER');
        paragraph.classList.toggle('print-center', caption || index < 2);
        paragraph.classList.toggle('print-heading', caption || (/\p{Lu}/u.test(text) && !text.includes('\n') && text === text.toUpperCase()));
        return paragraph;
    }));
    const heading = [...area.children].find(p => p.textContent === 'PARTICULARS OF EXECUTION');
    if (heading) {
        const table = document.createElement('table');
        while (heading.nextElementSibling?.textContent.includes(' | ')) {
            const item = heading.nextElementSibling;
            const index = item.textContent.indexOf(' | ');
            const row = table.insertRow();
            row.insertCell().textContent = item.textContent.slice(0, index);
            row.insertCell().textContent = item.textContent.slice(index + 3);
            item.remove();
        }
        if (table.rows.length) heading.after(table);
    }
    area.style.fontFamily = $('font').value;
    area.style.fontSize = $('size').value + 'pt';
    window.print();
};
function clearCaseScreen() {
    clearPluginPanel();
    caseId = null;
    record = null;
    insights = null;
    timelineChanges = null;
    reviewSnapshot = null;
    renderInsights();
    $('timelineChanges').replaceChildren();
    chatEntries = [];
    renderHistory();
    if ($('caseFileDialog').open) $('caseFileDialog').close();
    clearPDFs();
    resetAnalysis();
    demo = false;
    unlocked = 0;
    $('procedureStage').value = 'unknown';
    $('language').value = 'English';
    $('kind').value = 'Case brief';
    delete $('kind').dataset.manual;
    delete $('kind').dataset.stage;
    $('filingRoute').replaceChildren();
    previousTimeline = '';
    previousDemand = '';
    $('formatFields').replaceChildren();
    renderDraftFields();
    updateProcedureQuestion();
    for (const id of ['story', 'draftText', 'sender', 'recipient', 'demand',
        'reference', 'subject', 'facts', 'enclosures', 'procedureDetails', 'recordEditor', 'clarification', 'template']) {
        $(id).value = '';
    }
    for (const id of ['caseContent', 'citationContent', 'printArea', 'practiceScenario']) {
        $(id).replaceChildren();
    }
    if ($('citationDialog').open) $('citationDialog').close();
    $('caseReview').hidden = true;
    $('documentOutput').hidden = true;
    $('confirmed').checked = false;
    $('consent').checked = false;
    $('mode').textContent = accountUsername ? 'Local workspace' : 'Guest';
    show(0);
}
$('clear').onclick = () => task(async () => {
    if (pluginRun) await request('chat-handoff/cancel');
    if (caseId) await request('clear');
    clearCaseScreen();
});

function refreshGuestTimer() {
    clearTimeout(idleTimer);
    idleTimer = setTimeout(() => finishGuest('Your session expired.'), (config?.guest_idle_seconds || 1800) * 1000);
}

function finishGuest(message = '') {
    const guest = guestToken;
    guestToken = null;
    accountUsername = null;
    renderAccount();
    $('accountForm').reset();
    clearTimeout(idleTimer);
    busy = false;
    clearCaseScreen();
    unlockButtons();
    notice('');
    $('guestStatus').textContent = message;
    if (!$('guestGate').open) $('guestGate').showModal();
    if (guest) {
        fetch('/api/guest-end', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({guest}), keepalive: true,
        }).then(response => {
            if (!response.ok && response.status !== 401) throw new Error();
        }).catch(() => {
            if (!guestToken) $('guestStatus').textContent =
                'This workspace is cleared. The server will expire the session automatically if it did not receive the close request.';
        });
    }
}
$('guestGate').addEventListener('cancel', event => event.preventDefault());
function renderAccount() {
    $('accountName').hidden = !accountUsername;
    $('accountName').textContent = accountUsername || '';
    $('endGuest').textContent = accountUsername ? 'Sign out' : 'End session';
}

async function openSession(path, payload) {
    const buttons = ['startGuest', 'signIn', 'createAccount'].map(id => $(id));
    buttons.forEach(button => button.disabled = true);
    try {
        $('guestStatus').textContent = '';
        const response = await fetch('/api/' + path, {
            method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || 'Could not open the workspace.');
        guestToken = result.guest;
        accountUsername = result.username || null;
        renderAccount();
        $('mode').textContent = accountUsername ? 'Local workspace' : 'Guest';
        refreshGuestTimer();
        $('accountForm').reset();
        $('guestGate').close();
        $('story').focus();
    } catch (error) {
        $('guestStatus').textContent = error.message;
        $('accountPassword').value = '';
    } finally {
        buttons.forEach(button => button.disabled = false);
    }
}

$('startGuest').onclick = () => openSession('guest', {});
$('accountForm').onsubmit = event => {
    event.preventDefault();
    const creating = event.submitter?.id === 'createAccount';
    const username = $('username').value.trim();
    const password = $('accountPassword').value;
    openSession(creating ? 'register' : 'login', {username, password});
};
$('endGuest').onclick = () => finishGuest(accountUsername ? 'Signed out. Workspace cleared.' : 'Guest workspace cleared.');
window.addEventListener('pagehide', () => {
    if (guestToken) finishGuest();
});
window.addEventListener('pageshow', event => {
    if (event.persisted) finishGuest();
});
fetch('/api/config').then(r=>r.json()).then(c=>{
    config=c;
    $('accountForm').hidden = c.accounts === false;
    $('demoInstructions').hidden = c.accounts !== false;
    if (c.accounts === false) {
        $('consent').closest('label').hidden = !c.live;
        $('guestGate').classList.add('guest-only');
    }
    $('consent').disabled=!c.live;
    $('modeHelp').textContent = c.timeline_ai
        ? 'Case Companion uses its own AI to help order your story. Review the draft before confirming it.'
        : c.live && c.accounts === false
        ? 'Live AI can help organise an out-of-order story. If it is unavailable, turn it off to continue offline in English.'
        : c.live ? 'Local by default. OpenRouter requests require zero-retention routing.'
        : 'Review the timeline before confirming your case.';
    $('kind').replaceChildren(...Object.keys(c.document_formats).map(kind => new Option(kind, kind)));
    $('kind').value = 'Case brief';
    renderDraftFields();
}).catch(()=>{
    $('guestStatus').textContent = 'Could not reach Case Companion. Reload the page and try again.';
});

const pdfDocuments = new Map();

function selectedPages() {
    const pages = [];
    for (const [document, entry] of pdfDocuments) {
        for (const page of entry.pages) {
            if (page.selected) pages.push({document, page: page.page, text: page.text});
        }
    }
    if (pages.length > 8) throw new Error('Select up to eight PDF pages.');
    return pages;
}

function clearPDFs() {
    pdfDocuments.clear();
    if ($('passageDialog').open) $('passageDialog').close();
    $('passageText').textContent = '';
    $('passageTitle').textContent = '';
}

function passageLinks(value) {
    return esc(value).replace(/\[(D[1-9]\d{0,2}) p\.(\d{1,2})\]/g, (ref, id, page) => {
        const known = pdfDocuments.get(id)?.pages.some(row => row.selected && row.page === Number(page));
        return known ? `<button type="button" class="citation" data-passage="${id}:${page}">${ref}</button>` : ref;
    });
}

document.addEventListener('click', event => {
    const button = event.target.closest('[data-passage]');
    if (!button || busy) return;
    const [id, number] = button.dataset.passage.split(':');
    const entry = pdfDocuments.get(id);
    const passage = entry?.pages.find(row => row.page === Number(number));
    if (!passage) return;
    $('passageTitle').textContent = `${entry.name} · PDF page ${number}`;
    $('passageText').textContent = passage.text;
    $('passageDialog').showModal();
});

const officialSourceHosts = new Set([
    'api.sci.gov.in', 'consumeraffairs.gov.in', 'www.fssai.gov.in',
    'www.indiacode.nic.in', 'indiacode.gov.in', 'www.mha.gov.in', 'www.ncrb.mha.gov.in',
    'e-jagriti.gov.in', 'foscos.fssai.gov.in', 'aphc.gov.in', 'delhihighcourt.nic.in', 'highcourtchd.gov.in',
]);
function officialLink(value, label) {
    try {
        const url = new URL(value);
        if (url.protocol === 'https:' && !url.username && !url.password && !url.port &&
            officialSourceHosts.has(url.hostname)) {
            return `<a href="${esc(url.href)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>`;
        }
    } catch {
        // A missing or invalid source URL must not become a clickable link.
    }
    return '';
}

function judgmentExamples(examples = []) {
    if (!examples.length) return '<h3>Court examples</h3><p>This section has no reviewed example yet.</p>';
    return '<h3>Court examples</h3>' + examples.map(item => `
        <article class="card">
          <h4>${esc(item.title)}</h4>
          <p class="fine">${esc(item.court)} · ${esc(item.date)} · ${esc(item.reference)}</p>
          <p>${esc(item.takeaway)}</p>
          <p><strong>What to compare</strong> ${esc(item.difference)}</p>
          ${officialLink(item.url, 'Open official decision ↗')}
        </article>`).join('') + '<p class="fine">These examples were checked against the linked decisions. Later case history has not been comprehensively checked.</p>';
}

let chatEntries = [];
let fileAction = '';
const caseFileMagic = new TextEncoder().encode('CASECOMPANION1\n');
const caseFileLimit = 10_000_000;

function remember(speaker, title, text) {
    chatEntries.push({speaker, title, text});
    renderHistory();
}

function renderHistory() {
    $('historyPanel').hidden = !chatEntries.length;
    // Imported text is treated as user content and rendered without HTML.
    const fragment = document.createDocumentFragment();
    for (const entry of chatEntries) {
        const item = document.createElement('details');
        const summary = document.createElement('summary');
        summary.textContent = entry.speaker + ' · ' + entry.title;
        const body = document.createElement('pre');
        body.className = 'source-text';
        body.textContent = entry.text;
        item.append(summary, body);
        fragment.append(item);
    }
    $('chatHistory').replaceChildren(fragment);
}

function recordText(caseRecord) {
    const events = caseRecord.events.map(event => {
        const time = [event.date || event.day, event.time].filter(Boolean).join(', ');
        return [time, event.description, event.basis].filter(Boolean).join(' · ');
    });
    return ['What you want\n' + caseRecord.goal, caseRecord.summary,
        ...(caseRecord.next_step ? ['Suggested next step\n' + caseRecord.next_step] : []),
        'Location: ' + caseRecord.location,
        'Timeline\n' + events.join('\n'),
        ...['context', 'asked', 'evidence', 'questions', 'contradictions'].filter(key => caseRecord[key]?.length)
            .map(key => key[0].toUpperCase() + key.slice(1) + '\n' + caseRecord[key].join('\n'))].join('\n\n');
}

function analysisText({analysis: answer, sources}) {
    const laws = answer.laws.map(law => {
        const source = sources.find(item => item.id === law.source_id);
        return [source.title + ' · ' + source.section, law.relevance, law.issue, law.explanation,
            law.when_to_use, law.connection, law.missing, law.objection, law.evidence_status, source.url,
            ...(source.examples || []).map(example => [
                example.title, example.reference, example.takeaway, example.difference, example.url,
            ].filter(Boolean).join('\n'))]
            .filter(Boolean).join('\n');
    });
    const plan = answer.consumer_case;
    const strategy = plan && [plan.goal, ...plan.flags, ...plan.steps, ...plan.issues.map(i =>
        [i.title, i.status, i.question, i.action, ...i.events.map(n => 'E' + n), ...i.notes.map(n => 'N' + n),
            ...i.pages.map(p => p.ref), ...i.sections.map(s => plan.sections[s].section)].join(' · ')),
        ...Object.values(plan.sections).map(s => s.section + ' ' + s.url)].join('\n');
    const argumentsToTest = answer.hypotheses?.items.map(item => [
        'Hypothesis · ' + item.title, item.argument, 'Possible objection · ' + item.objection,
        'Check · ' + item.check, ...item.sources.map(s => s.title + ' ' + s.section + ' ' + s.url)
    ].join('\n')).join('\n\n');
    return [strategy, argumentsToTest, answer.overview, answer.procedure?.guidance, answer.court_guidance && courtGuidanceText(answer.court_guidance),
        answer.evidence_plan && evidencePlanText(answer.evidence_plan),
        ...laws, ...answer.next_steps, ...answer.limits, ...reviewChangeLines(answer.changes),
        ...answer.scenarios.map(item => [item.question, item.effect, item.preparation].join('\n'))]
        .filter(Boolean).join('\n\n');
}

function rememberDraft() {
    const draft = $('draftText').value;
    if (draft && !chatEntries.some(entry => entry.title === 'Document draft' && entry.text === draft)) {
        remember('Case Companion', 'Document draft', draft);
    }
}

function caseFileKey(password, salt) {
    const subtle = globalThis.crypto?.subtle;
    if (!subtle) throw new Error('Open the app on localhost or HTTPS to use encrypted case files.');
    return subtle.importKey('raw', new TextEncoder().encode(password), 'PBKDF2', false, ['deriveKey'])
        .then(key => subtle.deriveKey({name: 'PBKDF2', hash: 'SHA-256', salt, iterations: 600000},
            key, {name: 'AES-GCM', length: 256}, false, ['encrypt', 'decrypt']));
}

function openCaseFile(action) {
    if (action === 'export' && !record) {
        notice('Organise your story first to download the case conversation.');
        return;
    }
    fileAction = action;
    const exporting = action === 'export';
    $('caseFileTitle').textContent = exporting ? 'Download entire chat' : 'Import previous chat';
    $('caseFileHelp').textContent = exporting
        ? 'This file contains your conversation, timeline and any excerpts from older backups. Choose a password you can remember. You’ll need it to reopen the file.'
        : 'Choose a saved case file and enter its password. Import replaces the current workspace. Download the current chat first if you want to keep it.';
    $('caseFileInput').hidden = $('caseFileLabel').hidden = exporting;
    $('caseFileInput').required = !exporting;
    $('caseFilePassword').minLength = exporting ? 12 : 0;
    $('caseFileSubmit').textContent = exporting ? 'Download encrypted file' : 'Import case';
    $('caseFileDialog').showModal();
}

$('openBackup').onclick = () => openCaseFile('export');
$('openImport').onclick = () => openCaseFile('import');
$('closeCaseFile').onclick = () => $('caseFileDialog').close();
$('caseFileDialog').addEventListener('close', () => {
    $('caseFileForm').reset();
    $('caseFileStatus').textContent = '';
});
$('caseFileDialog').addEventListener('cancel', event => {
    if (busy) event.preventDefault();
});

$('caseFileForm').onsubmit = event => {
    event.preventDefault();
    task(async () => {
        const guest = guestToken;
        const password = $('caseFilePassword').value;
        const requireGuest = () => {
            if (guest !== guestToken || !$('caseFileDialog').open) throw new Error('Case file action cancelled.');
        };
        try {
            if (fileAction === 'export') {
                rememberDraft();
                const payload = {
                    version: 1, record, language: $('language').value, documents: selectedPages(),
                    story: $('story').value, history: chatEntries,
                    seen_questions: insights?.seen_questions || [], review_snapshot: reviewSnapshot,
                    stage: $('procedureStage').value, details: $('procedureDetails').value,
                    pendingUpdate: $('clarification').value,
                };
                const plain = new TextEncoder().encode(JSON.stringify(payload));
                if (chatEntries.length > 2000 || plain.byteLength > caseFileLimit - 60) throw new Error('This case exceeds the 10 MB file limit.');
                const salt = crypto.getRandomValues(new Uint8Array(16));
                const iv = crypto.getRandomValues(new Uint8Array(12));
                const key = await caseFileKey(password, salt);
                const sealed = await crypto.subtle.encrypt({name: 'AES-GCM', iv, additionalData: caseFileMagic}, key, plain);
                requireGuest();
                download(new Blob([caseFileMagic, salt, iv, sealed], {type: 'application/octet-stream'}), 'case-conversation.casecompanion');
            } else {
                const file = $('caseFileInput').files[0];
                if (!file || file.size > caseFileLimit) throw new Error('Choose a case file under 10 MB.');
                const bytes = new Uint8Array(await file.arrayBuffer());
                const offset = caseFileMagic.length;
                if (bytes.length < offset + 44 || caseFileMagic.some((byte, i) => byte !== bytes[i])) {
                    throw new Error('This file is not a Case Companion backup.');
                }
                const salt = bytes.slice(offset, offset + 16);
                const iv = bytes.slice(offset + 16, offset + 28);
                const key = await caseFileKey(password, salt);
                let saved;
                try {
                    const plain = await crypto.subtle.decrypt(
                        {name: 'AES-GCM', iv, additionalData: caseFileMagic}, key, bytes.subarray(offset + 28));
                    saved = JSON.parse(new TextDecoder().decode(plain));
                } catch {
                    throw new Error('Could not open the backup. Check the password and file.');
                }
                if (saved?.version !== 1 || !Array.isArray(saved.history) || saved.history.length > 2000 ||
                    !saved.history.every(entry => entry && ['speaker', 'title', 'text'].every(field => typeof entry[field] === 'string'))) {
                    throw new Error('This case file has an unsupported format.');
                }
                requireGuest();
                const restored = await request('import', {record: saved.record, language: saved.language, documents: saved.documents,
                    seen_questions: saved.seen_questions, review_snapshot: saved.review_snapshot});
                requireGuest();
                clearCaseScreen();
                caseId = restored.id;
                record = restored.record;
                insights = restored.insights;
                reviewSnapshot = restored.review_snapshot;
                chatEntries = saved.history;
                $('story').value = typeof saved.story === 'string' ? saved.story : '';
                $('clarification').value = typeof saved.pendingUpdate === 'string' ? saved.pendingUpdate : '';
                $('language').value = saved.language || 'English';
                $('procedureStage').value = Object.hasOwn(stageQuestions, saved.stage) ? saved.stage : 'unknown';
                $('procedureDetails').value = typeof saved.details === 'string' ? saved.details : '';
                updateProcedureQuestion();
                restorePassages(restored.documents);
                renderHistory();
                $('historyPanel').open = true;
                renderRecord();
                $('mode').textContent = 'Imported case';
                $('caseReview').scrollIntoView({behavior: 'smooth'});
                $('clarification').focus({preventScroll: true});
            }
            if ($('caseFileDialog').open) $('caseFileDialog').close();
        } catch (error) {
            if (guest === guestToken && $('caseFileDialog').open) $('caseFileStatus').textContent = error.message;
        }
    });
};

function restorePassages(documents) {
    for (const page of documents) {
        const id = page.document;
        if (!pdfDocuments.has(id)) {
            pdfDocuments.set(id, {name: 'Imported PDF excerpts', pageCount: 0, pages: []});
        }
        const entry = pdfDocuments.get(id);
        entry.pages.push({...page, selected: true});
        entry.pageCount += 1;
    }
}

$('guestGate').showModal();

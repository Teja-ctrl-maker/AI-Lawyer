# Case Companion project structure

| Path | Purpose |
| --- | --- |
| `server.py` | Local server entry point, guest sessions, routes and case review state. |
| `hosted.py`, `Procfile`, `requirements.txt` | Hosted website entry point and runtime dependencies. |
| `event_intake.py` | Before date sorting, `split_story` separates English background, questions, goals, locations and evidence from possible events. It keeps reported speech together and marks same-sentence continuations for date review. Unrecognized statements remain timeline candidates to avoid losing details. |
| `core.py` | Intake, timeline validation, legal retrieval, optional model requests and DOCX export. |
| `legal_retrieval.py` | Guest legal question answering. Searches the two complete Acts and reviewed excerpts, applies source-version checks, and produces cited answers or a coverage message. |
| `consumer_graph.py` | Builds a local SQLite FTS5 index of Consumer Protection Act paragraphs on first use. Searches with BM25, follows statutory and editorial links, and returns the parent text for clause citations. |
| `chat_handoff.py` | Temporary case sharing and draft validation for the private ChatGPT plugin. |
| `local_timeline.py`, `Dockerfile` | Timeline assistance and its runtime image. |
| `private_chat_plugin.py` | Private integration for sending and receiving draft timelines. |
| `static/` | Browser interface, styles and calls to the case API. |
| `research.py`, `pdf_worker.py`, `data/` | Reviewed legal sources, evidence passages and PDF extraction. |
| `data/consumer.pdf`, `data/consumer_act.json`, `scripts/index_consumer_act.py` | Official Gazette PDF, searchable index of sections 1–107, and the script that rebuilds the index. The guest website loads it from `/api/legal/consumer-protection-act`. |
| `data/food.pdf`, `data/food_safety_act.json`, `scripts/index_food_safety_act.py` | Official FSSAI PDF, searchable index of sections 1–101 and both schedules, and the script that rebuilds the index. The guest website loads it from `/api/legal/food-safety-and-standards-act`. |
| `case_intelligence.py`, `evidence_plan.py`, `court_guidance.py`, `legal_documents.py` | Follow-up questions, evidence planning, court comparisons and draft templates. |
| `tests/`, `submission/` | Automated checks and archived assignment outputs. |

Run `python server.py` for local development. The website turns an account into a draft timeline for the user to edit and confirm. Legal review and document drafting use the confirmed account. Users can download draft documents and case backups from the browser.

The timeline builder checks stated dates and times before presenting a draft. The documents in `submission/` record the assignment evaluation using fictional cases.

Long timelines use `core.timeline_batches` to group adjacent statements by day and model capacity. Explicit dates and clock times are sorted across the account. `LocalTimeline.organise` tries at most two ambiguous batches per intake and preserves the extracted order in any unprocessed or invalid batch. The browser groups the timeline into expandable sets of up to 24 statements, keeping the full case record for confirmation, updates and import. Run `python -m unittest discover -s tests -p test_long_timeline.py` for regression checks.

Run `python scripts/index_consumer_act.py` with PyMuPDF installed to rebuild the Consumer Protection Act index. The script checks the Gazette PDF hash. The index contains the Act as published on 9 August 2019 and links back to its source pages. The browser searches the index for exact section numbers and keywords. The reviewed source catalogue supplies case-specific recommendations.

Run `python scripts/index_food_safety_act.py` with PyMuPDF installed to rebuild the Food Safety and Standards Act index. The script checks the official FSSAI PDF hash and applies the verified Jan Vishwas amendments in sections 59, 61 and 63. These entries link to both the amending Act and its commencement notification. The Legal library opens either index and searches its sections and schedules.

After confirming a timeline, guests can send a question to `POST /api/legal-question`. `legal_answer` looks up explicit references, checks reviewed answer patterns, or retrieves a short ranked list. `LocalTimeline.choose_legal_passage` can select one passage using the existing loopback model. The backend renders approved wording or a source excerpt. Queries fall back to local retrieval when the model is unavailable, and ambiguous or unsupported questions can return a coverage message.

## Consumer case preparation

After confirmation, POST /api/analyse calls consumer_case.consumer_plan from server.py. The module uses case_intelligence.fact_map to link supplied pages to events and consumer_graph.graph to check section identifiers against the indexed Act. No external model calls or persistent storage are added. Events (E), notes (N), selected document pages, roles, issues, provisions and the goal are connected by labelled edges. static/app.js renders these as expandable issue rows and includes the strategy in the chat export. Update the latest stage and rerun the review to refresh the steps.

English phrase matching proposes checks, not legal findings. Evidence notes are self-reported. Page matches and conflict cues require human review. Missing years, older transactions, disputes about use for resale and completed refunds need individual assessment. This component does not file a complaint or compute an authoritative deadline.

Run python -m unittest discover -s tests -p test_consumer_case.py for assignment routing, additional fictional disputes, evidence associations, statutory links and procedure stages. Run python -m unittest discover -s tests for the complete suite.
## Arguments to test

After confirmation, server.py calls hypotheses.hypotheses during legal review. It uses the case graph and procedure stage to test consumer eligibility, timing, remedies, cause, service, representation and harm. It also pairs existing catalogue conditions with objections and offers limited factual alternatives when no provision is established. Priority indicates review order only. The generated hypotheses remain outside the confirmed facts and never establish guilt, liability or a probability of success.

Open Legal review → Compare both sides, or What-if practice. static/app.js renders the competing explanations, event numbers and source links, and includes the checks in the downloaded chat. Refresh the review after changing the account. Run python -m unittest discover -s tests -p test_hypotheses.py to check the rules, including the 20 assignment descriptions. Coverage depends on English wording and available sources. Unknown dates and changes to legislation need independent review.

## Formal pleadings

In Legal review, confirm the filing stage and update the review. In Drafts, select the actual proceeding before choosing a formal document. The interface keeps the review brief available when the route is unclear.

`specialist_pleadings.py` defines the eligible stages, forums, source links and fields for each formal draft. `legal_documents.py` validates the route and builds the editable text with the confirmed timeline. `core.py` renders the execution particulars as a two-column schedule in the default Word export. Custom Word templates retain their own formatting. The browser print layout uses the same schedule. No order dates, balances, grounds or court findings are inferred.

Run `python -m unittest discover -s tests -p test_specialist_pleadings.py`. Check current registry rules and prepare any supporting affidavit separately before filing.

## Criminal and constitutional drafts

`court_pleadings.py` registers BNSS conviction appeals, suspension pending appeal, two bail applications and three Article 226 writ forms through `specialist_pleadings.py`. The user selects the stage and proceeding, checks the law and forum, and supplies the grounds. The server checks that the route matches the stage and the acknowledgement matches the form. This cannot establish actual legal eligibility. Older CrPC proceedings, acquittal appeals, special statutory procedures and local affidavits are outside these forms.

Use Legal review → choose the latest step → update → Drafts → choose the proceeding. The linked Delhi and Punjab and Haryana High Court guides are examples. Check local rules and protect identities before entering information. Run `python -m unittest discover -s tests -p test_specialist_pleadings.py` for routing, confirmation and Word export tests.

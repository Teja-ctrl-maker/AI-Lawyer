# Case Companion project structure

| Path | Purpose |
| --- | --- |
| `server.py` | Local server entry point, guest sessions, routes and case review state. |
| `hosted.py`, `Procfile`, `requirements.txt` | Hosted website entry point and runtime dependencies. |
| `core.py` | Intake, timeline validation, legal retrieval, optional model requests and DOCX export. |
| `chat_handoff.py` | Temporary case sharing and draft validation for the private ChatGPT plugin. |
| `local_timeline.py`, `Dockerfile` | Timeline assistance and its runtime image. |
| `private_chat_plugin.py` | Private integration for sending and receiving draft timelines. |
| `static/` | Browser interface, styles and calls to the case API. |
| `research.py`, `pdf_worker.py`, `data/` | Reviewed legal sources, evidence passages and PDF extraction. |
| `case_intelligence.py`, `evidence_plan.py`, `court_guidance.py`, `legal_documents.py` | Follow-up questions, evidence planning, court comparisons and draft templates. |
| `tests/`, `submission/` | Automated checks and archived assignment outputs. |

Run `python server.py` for local development. The website turns an account into a draft timeline for the user to edit and confirm. Legal review and document drafting use the confirmed account. Users can download draft documents and case backups from the browser.

The timeline builder checks stated dates and times before presenting a draft. The documents in `submission/` record the assignment evaluation using fictional cases.

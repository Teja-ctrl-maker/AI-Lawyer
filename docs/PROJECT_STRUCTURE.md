# Case Companion project structure

| Path | Purpose |
| --- | --- |
| `server.py` | Local server entry point, guest sessions, routes and case review state. |
| `hosted.py`, `Procfile`, `requirements.txt` | Waitress server and installation instructions for hosted deployments. |
| `core.py` | Intake, timeline validation, legal retrieval, optional model requests and DOCX export. |
| `chat_handoff.py` | A temporary transfer of one draft to and from an active ChatGPT conversation. |
| `private_chat_plugin.py` | OAuth linking and MCP tool definitions for private, code-free transfers. |
| `static/` | Browser interface, styles and calls to the case API. |
| `research.py`, `pdf_worker.py`, `data/` | Reviewed legal sources, evidence passages and PDF extraction. |
| `case_intelligence.py`, `evidence_plan.py`, `court_guidance.py`, `legal_documents.py` | Follow-up questions, evidence planning, court comparisons and draft templates. |
| `tests/`, `submission/` | Automated checks and archived assignment outputs. |

Run `python server.py` locally or `python hosted.py` with the hosted dependencies behind HTTPS. Drafts and handoff data live in guest-session memory. Users download documents and case backups from the browser.

## ChatGPT handoff

The owner starts a handoff from the website. An active ChatGPT or Codex conversation uses the temporary code in the JSON request body for `POST /api/chat-handoff/read` and `POST /api/chat-handoff/submit`. The read response contains the story, evidence, selected excerpts and expected draft format. The submit response reports whether the draft passed validation. The code expires after ten minutes and is invalidated after a successful submission. Only the originating guest session can use `/api/chat-handoff/receive` to import the draft for confirmation. The browser uses `/api/chat-handoff/cancel` to discard an open handoff. Subsequent legal review uses the existing source library and review routes.

## Private ChatGPT plugin

`hosted.py` enables `PrivateChatPlugin` only for an HTTPS origin with a configured linking key. `server.py` serves discovery metadata and OAuth endpoints. A one-time OAuth link pairs the browser cookie with the access token used by ChatGPT. Each request is tied to that pairing and only one case can be shared at a time.

`static/app.js` sends the story and selected evidence to `/api/chat-handoff/plugin-share` on explicit request. ChatGPT calls `read_shared_case` and `submit_timeline_draft` at `/mcp`. The latter uses `ChatHandoff.submit` to validate the record and referenced evidence. The browser checks `/api/chat-handoff/plugin-status`, then calls `/api/chat-handoff/receive` to open the unconfirmed draft in the original tab. The existing timeline confirmation and legal review follow. This path uses no model API request from the application.

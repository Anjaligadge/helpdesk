# Changelog

## 1.0.0 (2026-12-04) first release

### Added
- Public ticket form and JSON import (`/api/import`, bearer token) for Hindi, Bangla, English and romanised Hinglish / Banglish.
- Language detection (script first, then a small model for Latin text), category and urgency prediction with confidence.
- Security keyword rules: hacked accounts, ransomware and phishing in all three languages become urgent or high and go to the Security queue.
- Editable routing rules, Triage queue for low confidence, agent reroute and correction with full ticket history.
- Agent workspace: queues, ticket page, internal notes, status changes, replies.
- Reply drafts in the customer's language and script, from a language model (optional) or built-in templates.
- SLA timers for the first reply (urgent 1h, high 4h, medium 8h, low 24h).
- Reports: volume, routing accuracy from agent corrections, response times, SLA results.
- Sign-in with roles (agent, admin), password hashing (scrypt), CSRF protection, secure session cookie, security headers.
- Rate limits on the public form and on sign-in; input validation and cleaning on every form and on import.
- One-command install (`python install.py`) with demo agents and 60 demo tickets; `run.py`; CLI (`setup`, `serve`, `reset-password`).
- Automated tests (detection, routing, SLA, drafts, workflow, security, CLI, accuracy floors) and a per-language accuracy report.

### Known limits
- Hindi and Bangla wording of the sample data and the reply templates has not been checked by a native speaker (`docs/reply_review.csv`).
- Accuracy on new wording is lower than on the sample set: category 75%, urgency 43% on the 60-ticket hold-out set (`docs/accuracy.md`).
- The language-model draft path has only been tested against a simulated server, not a live model.
- Rate limits are kept in memory (one server process). Sending a reply records it; no email is sent.

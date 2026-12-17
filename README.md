# Helpdesk: Hindi, Bangla and English with automatic routing



A support helpdesk that reads tickets written in Hindi, Bangla, English and romanised
Hinglish/Banglish, works out the language, category and urgency, and routes each ticket
to the right queue. Unsure tickets go to a Triage queue for a person to check.

**What it does**
- Detects language (script first, then a small model for Latin text) and predicts category and urgency with confidence scores
- Forces hacked-account, ransomware and phishing tickets to Security with high urgency
- Admin-editable routing rules, agent corrections, ticket history and a routing-accuracy report
- First-reply SLA timers and reply drafts in the customer's language and script
- Agent/admin logins, CSRF protection, rate limits and a one-command install

**Quick start** (Python 3.11+)
    python install.py     # installs, trains the model, loads 60 demo tickets, prints logins once
    python run.py         # then open http://127.0.0.1:8000

**Accuracy:** language detection is about 100%. On 60 new hand-written tickets, category is 75% and
urgency 43% (the sample set shows ~99%, but its wording repeats). Details: docs/accuracy.md

**Tech:** Python, FastAPI, SQLAlchemy, SQLite, scikit-learn, pytest · **Tests:** `python -m pytest -q`

Full documentation follows below.

Version 1.0.0. See `CHANGELOG.md`.

## 1. Install

You need **Python 3.11 or newer** (check with `python --version`; on Mac or Linux it may be `python3`).
Open a terminal in this folder (the one that contains `install.py`) and run:

```
python install.py
```

This takes 1 to 3 minutes. It creates a private environment in `.venv` (nothing is installed anywhere
else), installs the packages, trains the classifier, loads **60 demo tickets** and **three accounts**,
and prints the passwords **once**:

```
  username: admin    password: xxxxxxxxxxxxxx
  username: agent1   password: xxxxxxxxxxxxxx
  username: agent2   password: xxxxxxxxxxxxxx
```

Write them down. Passwords are different on every install.

Options: `python install.py --no-demo` (empty helpdesk with one admin), `python install.py --dev` (also install pytest).

## 2. Start

```
python run.py
```

Open http://127.0.0.1:8000 and press Ctrl+C in the terminal to stop. To change the port:
`python run.py --port 8080`. To let other computers on your network in, add `--host 0.0.0.0`
and read the Security section first.

## 3. Use it

| Who | Page | Address |
|---|---|---|
| Customer (no sign-in) | Submit a ticket | `/` |
| Agent | Queues and tickets, reports | `/queues`, `/reports` |
| Admin | Routing rules, users, system status | `/admin/rules`, `/admin/users`, `/admin/status` |

**Try it in two minutes**

1. On `/` submit: subject `Account hacked`, message `My account was hacked, I can see logins from another city.` You get a ticket number.
2. Sign in as `agent1`. Open **Queues**: the ticket is in **Security** and marked **urgent**.
3. Open the ticket. Click **Draft a reply**, edit the text, choose a status, send. The first reply stops the SLA timer.
4. Change the category or queue on the ticket page to reroute it. The change appears in the ticket's history.
5. Open **Reports**. The reroute is counted in **routing accuracy**.
6. Try the other languages, for example `मेरा अकाउंट हैक हो गया है` or `amar account hack hoyeche`.

**What an agent can do on a ticket:** reply (with a draft in the customer's language and script), add an
internal note, change the status (new, open, pending, resolved, closed), and correct language, category,
urgency or queue. Sending a reply records it in the conversation; no email is sent.

**What an admin can also do:** edit routing rules (first enabled rule by priority wins), add and disable
users, reset a password (shown once), and see system status. Under **My account** anyone can change their own password.

### How routing works

1. The text is checked for script. Devanagari gives Hindi and Bengali gives Bangla directly. Latin text is classified as English, Hinglish or Banglish by a small model.
2. A second model predicts category and urgency, each with a confidence between 0 and 1.
3. Keyword rules force hacked-account, ransomware and phishing messages to the security category with urgent (hacked, ransomware) or at least high (phishing) urgency.
4. If the weaker of the language and category confidence is below the threshold (default 0.45), the ticket goes to **Triage**. Otherwise the first enabled routing rule that matches picks the queue.
5. Agent corrections are saved with the history and feed the routing accuracy report. Only tickets an agent has handled are counted.

### SLA (first reply)

Urgent 1 hour, high 4, medium 8, low 24, on wall-clock hours, from when the ticket arrived until the
first reply. States: ok, due soon (a quarter of the time left), breached, met, met late, stopped (closed without a reply).

### Import tickets from another system

Set a token, start the helpdesk, then send JSON (up to 500 tickets per request):

```
HELPDESK_IMPORT_TOKEN=choose-a-long-random-value python run.py     # Windows PowerShell: $env:HELPDESK_IMPORT_TOKEN="..."; python run.py
curl -X POST http://127.0.0.1:8000/api/import -H "Authorization: Bearer choose-a-long-random-value" \
  -H "Content-Type: application/json" -d '[{"name":"Rahul","email":"rahul@example.com","subject":"Account hacked","message":"Mera account hack ho gaya hai, please madad kijiye."}]'
```

The reply lists created ticket numbers and any rejected items with the reason. Without a token the import is switched off.

## 4. Configure

Everything has a working default. To change something, copy `settings.example.toml` to `settings.toml`
(same folder), edit it and restart. Each option is explained in the example file. The groups are
`[database]`, `[routing]` (Triage threshold), `[display]` (timezone), `[sla]`, `[llm]` and `[security]`.

**Reply drafts from a language model (optional).** By default drafts come from built-in templates.
To use a model, install a local server such as [Ollama](https://ollama.com), run `ollama pull llama3.1`,
and set `enabled = true` under `[llm]`. Any OpenAI-compatible endpoint works. Put the API key in the
environment variable named by `api_key_env`, never in the file. If the model is down, slow or answers
in the wrong script, the template is used, and the page always says which one produced the draft.

Environment variables: `HELPDESK_DB` (database url), `HELPDESK_SECRET_KEY` (cookie signing key; otherwise
one is generated in `data/secret.key`), `HELPDESK_IMPORT_TOKEN`, `HELPDESK_LLM_API_KEY`.

## 5. Security

- Passwords are hashed with scrypt; the generated ones are shown once. Sign-in is rate limited (8 failures per username and 40 per address per 15 minutes).
- The public form allows 5 tickets per address per 10 minutes. Over the limit the visitor sees a plain message and a wait time.
- Sessions use a signed, HttpOnly cookie. Every agent and admin action that changes data needs a CSRF token. Pages send a content security policy and other security headers.
- All input is checked: length limits, valid email, control characters removed. Text is escaped when shown.
- No secrets are in the code or the settings file. The cookie key and keys come from a private file or environment variables.
- The helpdesk speaks plain HTTP. For anything other than your own computer, put it behind an HTTPS proxy and set `secure_cookies = true`.
- Rate limits are kept in memory for one server process.

## 6. Troubleshooting

| Problem | Fix |
|---|---|
| `python` is not found | Install Python 3.11+ from python.org (tick "Add to PATH" on Windows). On Mac/Linux use `python3`. |
| "Python 3.11 or newer is needed" | Install a newer Python and run the installer with it. |
| `install.py` fails while installing packages | Check your internet connection and run `python install.py` again; it continues where it stopped. |
| "The helpdesk is not installed yet" | Run `python install.py` first, from the folder that contains it. |
| Port 8000 is already in use | `python run.py --port 8080` |
| I lost the admin password | `.venv/bin/python -m app.cli reset-password admin` (Windows: `.venv\Scripts\python -m app.cli reset-password admin`). |
| "Too many attempts" at sign-in | Wait the number of minutes shown, or restart the helpdesk. |
| PowerShell refuses activation scripts | You do not need to activate anything; use `python install.py` and `python run.py`. |
| Want a fresh start | Stop the helpdesk, delete `data/helpdesk.db`, `data/secret.key`, `data/models`, run `python install.py`. |
| Health check | http://127.0.0.1:8000/health shows `ok` when the database is reachable. |

Logs are printed in the terminal. Passwords are never logged.

## 7. Uninstall

Stop the helpdesk (Ctrl+C) and delete this folder. Everything it created (`.venv`, `data/helpdesk.db`,
`data/secret.key`, `data/models`) is inside it. Nothing is installed elsewhere on the computer.

## 8. Accuracy

Full tables: `docs/accuracy.md` (rebuild with `python scripts/evaluate.py`).

| Language | Detection (sample, 5-fold) | Category (sample) | Detection (new wording) | Category (new wording) | Urgency (new wording) |
|---|---|---|---|---|---|
| English | 100% | 100% | 100% | 75% | 25% |
| Hindi | 100% | 98.5% | 100% | 85% | 50% |
| Bangla | 100% | 99.5% | 100% | 65% | 55% |
| All 600 / 60 | 100% | 99.3% | 100% | 75% | 43% |

"Sample" is the 600 generated tickets, cross-validated; the wording repeats, so it is optimistic.
"New wording" is 60 hand-written tickets the model never saw, the honest number. Language detection
is dependable, including romanised text. Category and especially urgency are weak on wording the model
has not seen, which is why low-confidence tickets go to Triage and why agents can correct anything.
More varied real tickets are the main way to improve this.

## 9. Tests

```
python install.py --dev
.venv/bin/python -m pytest -q          # Windows: .venv\Scripts\python -m pytest -q
```

About 270 tests cover detection, routing rules, SLA logic, reply drafts, the ticket workflow, sign-in and
security, the command line, and per-language accuracy floors.

## 10. Known limits

- Hindi and Bangla sample data and reply templates have not been checked by a native speaker. The 20 drafts to check are in `docs/reply_review.csv`; notes in `docs/dataset_review.md`.
- The language-model draft path is tested with a simulated server, not a live model.
- Replies are recorded, not emailed.
- One server process, SQLite database: right for a small team, not for large volumes.

## Layout

```
install.py, run.py     install and start
app/                   web app: routes, models, routing, SLA, drafts, reports, security, templates
app/classify/          script detection, security rules, model training and prediction
data/                  sample and hold-out tickets (database, model and key are created here)
scripts/               generate_dataset.py, evaluate.py, export_reply_review.py
tests/                 automated tests
docs/                  accuracy report, dataset review notes, reply review sheet
```

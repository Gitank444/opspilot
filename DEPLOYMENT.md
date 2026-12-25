# Deploying the public demo

`streamlit_app.py` runs OpsPilot as a public demo on [Streamlit Community Cloud](https://docs.streamlit.io/deploy/streamlit-community-cloud). It needs no API key and no secrets. For local use with Ollama or the Anthropic API, keep using `python run.py`.

## Settings on Streamlit Community Cloud

| Setting | Value |
|---|---|
| Main file path | `streamlit_app.py` |
| Python version (Advanced settings) | 3.12 |
| Secrets | leave empty |

Packages come from `requirements.txt`. The theme comes from `.streamlit/config.toml`, and the fonts from `static/`.

## Before the first push

1. Run `git status` after `git add .` and check that `.env`, `.venv`, `data` and `*.db` files are not listed.
2. Your commit email becomes public in a public repository. GitHub offers a private `noreply` address under Settings, Emails.

## How the demo differs from local mode

- **One process.** The first visit starts FastAPI in a background thread on 127.0.0.1 with a free port. Later visits and reruns reuse it. The API cannot be reached from the internet.
- **Private sessions.** Every browser session gets a random 256-bit ID and its own temporary database. An incident, investigation, stream, approval or audit entry of another session answers "not found".
- **Replay only.** The backend refuses live models, ignores `.env` and drops any API key it finds in the environment.
- **Temporary data.** A session is deleted when the visitor leaves, after 30 minutes without activity, or after 4 hours. Reloading the browser page starts a new session. A restart of the app deletes everything.

## Limits

Defaults are in `opspilot/config.py`, section "Public demo".

| Limit | Default |
|---|---|
| Active sessions | 20 |
| Investigations at the same time | 5 |
| Time per investigation | 90 s |
| Request size | 16 KB |
| Operator name, approval note | 60 and 500 characters |

## Check it

```powershell
.\.venv\Scripts\python.exe scripts\smoke_test.py
```

This starts the demo, opens five browser sessions and checks the page and the fonts. GitHub Actions runs it on Linux with `requirements.txt`, prints the peak memory and fails above 900 MB.

## Updates and problems

- A push to the deployed branch updates the app. Visitors get a new session.
- **Manage app** (bottom right, visible only to you) shows the log and has **Reboot app**.
- An app without visitors for 12 hours goes to sleep. The next visitor can wake it with a button.
- Raise a version in `requirements.txt` only after the tests pass with it.

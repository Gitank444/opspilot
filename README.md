# OpsPilot

OpsPilot is an on-call engineer built around a language model: it investigates an incident in a simulated online shop, writes a report in which every cited piece of evidence is checked in code, and proposes a fix. The fix runs only after a person approves it.

**Live demo:** https://opspilot-gitank.streamlit.app (scripted replay, no AI model runs; it may need a moment to wake up)

![Overview page during an active incident: the gateway raised the alert, and the affected path is highlighted down to payments](docs/screenshots/overview-incident.png)

![Short recording: the failure spreads through the map, the agent investigates, a fix is approved and the services recover](docs/demo.gif)

The recording uses replay mode and is sped up in places.

## Why I built it

During an incident, the service that raises the alert is often not the one that is broken, and the most recent release is often innocent. Finding the cause means connecting logs, metrics, dependencies and deployments from several services.

A language model can do that kind of reading, but three things make it hard to trust: it can cite evidence that does not exist, it can follow instructions hidden in the data it reads, and it can suggest a harmful change with great confidence. I wanted to see how far those problems can be handled with ordinary engineering around the model, and to measure the result instead of judging it by one good demo.

## How an investigation works

1. **An incident starts.** You pick one of 12 scenarios. The simulator generates logs, metrics and a deployment history for five services, including misleading signals.
2. **The agent gets the alert.** It sees the symptom, never the cause.
3. **It gathers evidence.** In each step the model can call six read-only tools: `search_logs`, `query_metrics`, `get_dependencies`, `list_deployments`, `get_diff` and `search_runbooks`. It also records hypotheses and marks them as supported or rejected.
4. **It submits a report** with root cause, origin, confidence, evidence, timeline, rejected hypotheses and one proposed fix.
5. **The code checks the report.** Every cited ID must exist and must have been returned by a tool in this investigation. Reports with invalid citations or obvious gaps, such as a blamed deployment whose diff was never read, are sent back at most twice. Whatever is still invalid is flagged.
6. **A person decides.** Approving applies the simulated fix. The simulator then generates the next 30 minutes of metrics. A wrong fix changes nothing, and the incident stays open.

![Investigation page during a run: steps on the left, the evidence each one returned on the right, and the hypotheses beside them](docs/screenshots/investigation.png)

![Report page with root cause, checked evidence and the separate approval panel](docs/screenshots/report.png)

## Architecture

```mermaid
flowchart LR
    UI["Streamlit dashboard<br/>dashboard/"] -->|"HTTP and SSE"| API["FastAPI<br/>opspilot/api"]
    API --> SVC["OpsPilotService<br/>opspilot/service.py"]
    SVC --> DB[("SQLite<br/>opspilot/store.py")]
    SVC --> LOOP["InvestigationAgent<br/>opspilot/agent/loop.py"]
    LOOP --> PROV["ModelProvider<br/>opspilot/providers"]
    PROV --> OLL["Ollama"]
    PROV --> ANT["Anthropic API"]
    PROV --> REP["Replay script"]
    LOOP --> TOOLS["Toolbox<br/>opspilot/agent/tools.py"]
    LOOP --> CIT["Citation check<br/>opspilot/agent/citations.py"]
    TOOLS --> VIEW["IncidentView<br/>opspilot/simulator"]
    TOOLS --> RAG["Runbook search<br/>opspilot/rag"]
    SVC -->|"after approval"| FIX["Simulated fix<br/>opspilot/remediation.py"]
    FIX --> TRUTH["Ground truth<br/>opspilot/vault"]
    EVAL["Evaluation<br/>opspilot/evaluation"] --> LOOP
    EVAL --> TRUTH
```

The agent and its tools have no path to the ground truth. `tests/test_isolation.py` checks this by following their imports and by searching the output of the incident data tools in all 12 scenarios.

## Features

- 12 seeded scenarios with 8 failure types across 5 services
- An agent loop without a framework: step limit, retries, input validation, tool timeouts
- Runbook search that combines BM25 and local embeddings over 12 runbooks
- Three modes: a local Ollama model, the Anthropic API, or a scripted replay without a model
- Backend-enforced approval, and an audit log of tool calls and decisions
- An evaluation command that compares the agent with a single-prompt baseline

## Quick start on Windows

You need Python 3.11 or newer and Git. In PowerShell:

```powershell
git clone https://github.com/Gitank444/opspilot.git opspilot
cd opspilot
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe run.py
```

The dashboard opens at http://127.0.0.1:8501 and the API documentation is at http://127.0.0.1:8000/docs. Press Ctrl+C to stop both.

Without further setup OpsPilot runs in **replay mode**, which needs no API key and no model. Replay plays a prepared script through the real tools, citation check and approval. It shows how the system works, not how well a model performs, and the dashboard labels it as replay.

To try it: click **Break the system**, then **Investigate**, **Start investigation**, **Review report** and **Approve fix**. To see a fix fail, tick **Wrong-diagnosis script** before you start.

### Using a real model

The mode can be changed on the Investigation page once a model is ready.

For a local model, install [Ollama](https://ollama.com) and run:

```powershell
ollama pull qwen2.5-coder:7b
ollama pull nomic-embed-text
```

The second model is optional and only affects runbook search. Without it, OpsPilot uses a small built-in embedding model.

For the Anthropic API, copy the settings file and set `ANTHROPIC_API_KEY` in it:

```powershell
Copy-Item .env.example .env
```

API usage is billed. The default model, `claude-opus-5-6`, requires 30-day data retention in your organization. Restart `run.py` after changing `.env`.

## Configuration

All settings are optional and are read from `.env` or environment variables.

| Variable | Default | Meaning |
|---|---|---|
| `OPSPILOT_PROVIDER` | `replay` | Default mode: `replay`, `ollama` or `anthropic` |
| `OPSPILOT_OLLAMA_URL` | `http://127.0.0.1:11434` | Address of the Ollama server |
| `OPSPILOT_OLLAMA_MODEL` | `qwen2.5-coder:7b` | Ollama model; it must support tool calls |
| `OPSPILOT_OLLAMA_NUM_CTX` | `12288` | Context window in tokens |
| `ANTHROPIC_API_KEY` | empty | Enables the Anthropic mode |
| `OPSPILOT_ANTHROPIC_MODEL` | `claude-opus-5-6` | Anthropic model |
| `OPSPILOT_ANTHROPIC_EFFORT` | `medium` | `low`, `medium`, `high`, `xhigh` or `max` |
| `OPSPILOT_EMBEDDINGS` | `auto` | `ollama`, `lsa` (built in), or `auto` to use Ollama if available |
| `OPSPILOT_EMBED_MODEL` | `nomic-embed-text` | Ollama embedding model |
| `OPSPILOT_MAX_STEPS` | `14` | Model calls per investigation, 3 to 50 |
| `OPSPILOT_TOOL_TIMEOUT_S` | `10` | Time limit for one tool call |
| `OPSPILOT_MODEL_TIMEOUT_S` | `240` | Time limit for one model call |
| `OPSPILOT_REPLAY_DELAY_S` | `0.9` | Pause between replay steps |
| `OPSPILOT_RECOVERY_REVEAL_S` | `20` | Seconds in which the 30 minutes after a fix are shown |
| `OPSPILOT_API_PORT` | `8000` | API port |
| `OPSPILOT_DASHBOARD_PORT` | `8501` | Dashboard port |

## Evaluation

```powershell
.\.venv\Scripts\python.exe -m opspilot.evaluation --provider ollama
.\.venv\Scripts\python.exe -m opspilot.evaluation --provider anthropic
```

The command runs the agent and a baseline on all 12 scenarios and compares the reports with the labelled answers. The root cause counts as correct only if both the failure type and the originating service are right. Runs without a valid report count as wrong. Replay is refused.

The baseline is the same model with a single prompt that contains the alert, the dependencies, the most severe log groups, metric summaries and the deployment list. It uses the same report format and gets one chance to repair a badly formatted report. It does not see diffs or runbooks.

Full results are saved to `results/latest.json` and `results/latest.md` and shown on the Evaluation page. Runs with `--limit` or `--system` are partial and go to `results/partial`.

### Results

Measured on 24 December 2026 with `qwen2.5-coder:7b` on Ollama (laptop, RTX 3050 with 6 GB), one run per scenario:

| Metric | Agent | Baseline |
|---|---:|---:|
| Root cause correct | 4 of 12 (33%) | 3 of 12 (25%) |
| Originating service correct | 8 of 12 (67%) | 7 of 12 (58%) |
| Correct fix proposed | 4 of 12 (33%) | 5 of 12 (42%) |
| Citations valid | 90% | 100% |
| Runs with a valid report | 10 of 12 (83%) | 9 of 12 (75%) |
| Average steps | 11.5 | 1.2 |
| Average time | 162 s | 25 s |
| Input / output tokens | 525,073 / 30,785 | 50,405 / 4,315 |

With this small local model, the agent is not clearly better than a single prompt. It found one more root cause, proposed one fewer correct fix, and used about ten times as many input tokens. A gap of one scenario is within chance. What the loop does provide at any accuracy is that invalid citations are flagged and no fix runs without approval.

The average time of the agent is dominated by one run that took 1,081 s; the median is 60 s. The laptop was also used for other work during the run, so treat all times as approximate.

The Anthropic mode has not been evaluated, because I had no API key. Its request format is only covered by tests with a fake client.

## Design decisions

| Decision | Why | Cost |
|---|---|---|
| Own agent loop, no framework | Every rule is visible and testable | I maintain retries and message formats for each provider |
| Citations checked in code | Invented evidence is caught reliably | It proves that evidence exists, not that it supports the claim |
| Read-only tools, separate approval | A misled model still cannot change anything | Every fix waits for a person |
| Withhold log text that looks like instructions | Blocks simple prompt injection and warns the reader | Pattern matching can be bypassed, so it is only an extra layer |
| Events stored in SQLite, then streamed | Reloading a page never restarts an investigation | Suited to one machine, not to a cluster |
| Approval as a conditional SQL update | Two clicks cannot apply a fix twice | None worth mentioning at this size |
| Streamlit for the interface | The whole project stays in Python | It reruns the page on every click, so all state that matters lives on the server |
| Animation with CSS and SVG only | No JavaScript to maintain; reruns replay nothing because unchanged state gives unchanged markup | The map is hand-drawn SVG with a fixed layout |

## Project structure

```text
opspilot/
  simulator/    scenarios, data generator, service topology, fix actions
  vault/        labelled answers, used only for scoring and simulated fixes
  agent/        loop, prompts, tools, report schema, citation check, injection filter
  rag/          runbooks, embeddings, hybrid search
  providers/    Ollama, Anthropic and replay behind one interface
  evaluation/   baseline, scoring, command line runner
  api/          HTTP routes and event stream
  service.py    use cases
  store.py      SQLite
dashboard/
  theme.py      all colours, type, motion and styles
  stage.py      headline and animated service map
  motion.py     decides when something may animate
  static/fonts/ Inter and JetBrains Mono, with their SIL Open Font License texts
  components.py, kpis.py, charts.py, views/
tests/
run.py          starts the API and the dashboard
streamlit_app.py  public demo for Streamlit Community Cloud, see DEPLOYMENT.md
scripts/        smoke test of the public demo
```

## Development

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy .
```

The tests use fake models, so they need no API key and no Ollama. The GitHub Actions workflow in `.github/workflows/ci.yml` runs the same checks, with tests on Windows and Linux. It also starts the public demo on Linux.

## Public demo

`streamlit_app.py` runs a replay-only version for Streamlit Community Cloud. Each visitor gets a separate temporary session, and the backend refuses live models. [DEPLOYMENT.md](DEPLOYMENT.md) explains the setup and the limits.

## Limitations

- **All incidents are simulated.** Services, logs, metrics and fixes are generated, and each incident has exactly one cause. Results here say little about real production systems.
- 12 scenarios with one run each is a small sample. One or two scenarios more or less can be chance.
- I improved the prompts and the loop after reading traces of two of the evaluated scenarios (`drill-3a7c` and `drill-d23e`), so this is not a held-out test.
- The confidence in a report is stated by the model and is not calibrated.
- There is no login. The servers listen on localhost only, and the operator name in the audit log is not verified.
- One incident can be active at a time.

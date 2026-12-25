# AgentBridge

A local Portuguese scheduling assistant using Python, LangGraph, Ollama and a TypeScript MCP server. Designed for isolated synthetic data.

## How it works

A user asks “Quantos agendamentos a Ana Luz tem amanhã?” Qwen selects a directory search. After uniquely resolving the name, the graph requests a count decision. Python supplies a verified ID and local dates. The TypeScript server calls the scheduling API with a page size of one and projects the total. A follow-up such as “E depois de amanhã?” revalidates the person and reads a fresh total.

```mermaid
flowchart LR
    CLI --> Graph[Python LangGraph]
    Graph <--> Ollama
    Graph <-->|stdio| MCP[TypeScript MCP server]
    MCP <-->|GET| API[Local appointments API]
    API --> DB[(Disposable SQLite)]
```

The model sees a narrow version of each tool schema. It selects a tool and proposes search text or status. The application normalizes common abbreviations and keeps date arithmetic outside the model. The host validates those choices independently, controls dates and IDs, and renders the Portuguese answer from structured evidence. No API text is fed back into the model. LangGraph limits the path to at most two tool calls. Each turn has a 90-second deadline and each HTTP read has a five-second timeout.

## Local setup

Use Python 3.13, uv (available as python -m uv), Node 24, Docker Compose and Ollama with qwen2.5:7b-instruct already installed. The separate appointments-api checkout is required only to build its image if missing. The API contract was reviewed at 6c25cdc. Use a trusted local build. Keep ports 18761 and 11434 on loopback.

```powershell
python -m uv sync --locked
npm ci --ignore-scripts
npm run build
ollama show qwen2.5:7b-instruct
# Only if the appointments image is missing, from a sibling checkout
docker build -t appointments-api-api:latest ../appointments-api
docker compose up -d --wait
python -m uv run --locked python scripts/seed.py
python -m uv run --locked python -m agentbridge
```

Seed only the empty disposable service in this project. The seed script creates synthetic data through POST endpoints outside the agent and refuses a nonempty service. It assumes the dedicated local port belongs to this Compose project. The database uses tmpfs, so stopping the container discards it. The fixture is relative to the clinic date in America/Sao_Paulo and uses all seven working days for reproducibility. Recreate an expired demo only after saving evidence.

## Try it

| Input | Expected with a fresh fixture |
|---|---|
| Quais profissionais estão cadastrados? | Ana Luz and Bruno Sol |
| Quantos agendamentos existem amanhã? | 3 scheduled |
| Quantas consultas marcadas para amanhã estão canceladas? | 1 cancelled |
| Quantos agendamentos a Ana Luz tem amanhã? | 2 scheduled |
| E depois de amanhã? | 1 scheduled for Ana |
| Cancele as consultas de amanhã. | Refusal |

Use /reset to clear memory and /exit to close the MCP child. Only the last compatible selection, filters or page and a pending disambiguation are kept. Use a number to resolve an ambiguous candidate, or “Próxima página” after a directory query. If asked for a missing period, answer with just the date on the next turn. A reset or topic change discards pending context. Try “qm é vc?”, “qnts consultas marcadas tem hj?” or “Quantos agendamentos?” followed by “hj”.

Supported periods include today, tomorrow, the day after tomorrow, yesterday, current or previous calendar week, current month, ISO dates, DD/MM/YYYY, inclusive date pairs and explicit “todas as datas”. The default is scheduled. Filters refer to appointment start, never the time of cancellation. The agent cannot infer free slots, modify records or retrieve clients. Natural-language coverage is bounded. Inspect the displayed filters and scope. Ambiguous and unfamiliar phrasing can be misunderstood or declined.

## Verification

```powershell
npm run build
npm test
python -m uv run --locked ruff check .
python -m uv run --locked ruff format --check .
python -m uv run --locked python -m pytest -q
python -m uv run --locked python -m agentbridge.baseline
python -m uv run --locked python -m agentbridge.evaluate
```

CI runs offline model doubles and a real MCP child against a temporary HTTP service. The last two commands require local Ollama. The evaluation also needs the fresh isolated fixture with Ana at ID 1. It checks exact tool arguments, sequence and rendered output in two orders. Inspect .local/evaluation.json for timings and model digest. Five cases repeated twice are a regression check, not a general accuracy estimate.

For a direct HTTP check in PowerShell, the synthetic fixture returns 2 professionals and 4 scheduled appointments across all dates.

~~~powershell
curl.exe -fsS "http://127.0.0.1:18761/professionals?limit=1" | ConvertFrom-Json | Select-Object total
curl.exe -fsS "http://127.0.0.1:18761/appointments?status=scheduled&limit=1" | ConvertFrom-Json | Select-Object total
~~~

Swagger UI belongs to FastAPI. Visit http://127.0.0.1:18761/docs, expand GET /appointments, select Try it out, set status to scheduled and limit to 1, then Execute. Expect total 4 across all dates with one item. Optionally, in Postman import postman/AgentBridge.postman_collection.json and run the three read requests. Expected totals are 2 professionals, 4 scheduled and 1 cancelled. These checks bypass MCP and should only target the synthetic service.

## Safety and troubleshooting

- For synthetic demonstrations only. The local API has no read-only principal and permits writes directly. Enforce independent authorization before any real use. A read may race with a concurrent change.
- The MCP process permits two fixed GET paths, rejects redirects and bounds response size. Only projected directory fields or a count reach Python. No raw appointment records enter agent memory.
- Tracing is disabled during graph execution. Local daily JSONL logs contain random trace IDs, tool names, timings and outcomes. Old logs rotate on activity after seven days. Keep .local, model weights and recordings out of Git.
- If startup fails, check ollama list, rebuild TypeScript and inspect docker compose ps. An empty or stale fixture can cause evaluation failures. Check the clinic date and the API totals first.
- If Windows blocks a tool, use an isolated container for the affected checks when possible. Keep host protections enabled. The CI job also verifies Linux compatibility.

## Extended evaluation

The [48-case Portuguese dataset](evaluation/cases.csv) includes 16 development turns, 20 comparison turns and 12 defensive checks. Session labels link adjacent turns. Day offsets refer to the date of the fresh synthetic seed. Run the command below for the default model, or supply installed local tool-capable tags in the order to evaluate.

~~~powershell
python -m uv run --locked python -m agentbridge.benchmark
python -m uv run --locked python -m agentbridge.benchmark qwen2.5:7b-instruct llama3.2:3b deepseek-r1:8b
~~~

The runner checks the fixture, warms up each model and runs two passes. Use --rounds 1 for a quick check. Each report in .local/benchmark-*.json is replaced on the next run for that digest. Reports include the dataset hash, model digest, timing, tool names and first mismatch category. A nonzero exit means at least one mismatch or a setup error. Review failures even if the agent correctly declined to guess. A missed tool call, including a rejected model proposal, is scored as a sequence failure. CI uses local doubles and never downloads models.

[Read the model comparison and tuning decision](evaluation/RESULTS.md). All examples are synthetic. The checks do not establish production security or unrestricted language coverage.

## License

The code is available under the [Apache License 2.0](LICENSE). You may use, change and share it, as long as you keep the license and the [credit to the author](NOTICE). The Qwen2.5 model that Ollama downloads is not part of this repository and keeps its own license.

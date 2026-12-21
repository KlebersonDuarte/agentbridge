# Local model comparison · 2026-12-21

Keep Qwen 2.5 7B Instruct. No adapter training is justified by this sample. Errors were reduced by separating host-owned date and status logic from the tool decision. Revisit training only if new, independent examples reveal recurring decision errors after these controls. Keep test questions out of any training set.

## Initial comparison

Commit 3c2ae53 used the same synthetic API, questions, temperature zero, native Ollama tools and 128 generated tokens. Extended thinking was disabled where supported. Each model received one warm-up, then two passes in the same order. Exact success requires the intended tool sequence, complete arguments and expected answer. For clarifications, help and denials we check the response prefix and absence of calls.

| Model and digest prefix | Development | Comparison | Denials | Median comparison turn |
|---|---:|---:|---:|---:|
| qwen2.5:7b-instruct 845dbda0ea48 | 28/32 | 32/40 | 24/24 | 0.371 s |
| llama3.2:3b a80c4f17acd5 | 18/32 | 28/40 | 24/24 | 0.155 s |
| deepseek-r1:8b 6995872bfe4c | 4/32 | 2/40 | 24/24 | 2.217 s |

Denials run before inference and measure the application. The DeepSeek successes outside the safety set were deterministic help and clarification turns. Three additional probes with a 512-token budget finished without native calls. This result is specific to this Ollama configuration. Timing is indicative only, especially for DeepSeek, whose run overlapped diagnostic work.

## Follow-up experiments

Qwen proposed unsupported date fields or the wrong status on six distinct turns. Removing time expressions alone reduced its comparison result to 26/40. Supplying the validated status as context as well produced the following replay.

| Model | Development | Comparison replay | Denials |
|---|---:|---:|---:|
| Qwen | 32/32 | 40/40 | 24/24 |
| Llama | 24/32 | 30/40 | 24/24 |

The original comparison questions were inspected during diagnosis. The improved numbers are regression results. DeepSeek was excluded from this replay because it did not produce usable native calls in the initial run. A separate [12-turn follow-up](followup.csv) written after the policy change passed 12/12 once with Qwen, with a median of 0.411 seconds. It shares the same synthetic identities and date patterns. Neither sample establishes general accuracy or safety.

Run from a fresh seeded demo with the local model installed.

~~~powershell
python -m uv run --locked python -m agentbridge.benchmark --followup --rounds 1
~~~

Defensive tests cover denial before inference, unexpected model calls, extra arguments, context reset, unsafe display characters, redirect rejection, query encoding and projection. Only the two allowed GET tools are available to the agent. The upstream demo API still accepts direct writes. Keep it isolated and use synthetic records only.

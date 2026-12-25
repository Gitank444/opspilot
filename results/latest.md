# Evaluation results

- Model: `qwen2.5-coder:7b` (ollama)
- Retrieval: `bm25+ollama:nomic-embed-text`
- Started: 2026-12-24T20:50:35+00:00
- Finished: 2026-12-24T21:28:09+00:00
- Step limit: 14
- Suite size: 12 scenarios, one run each

| Metric | Baseline | Agent |
|---|---:|---:|
| Scenarios run | 12 | 12 |
| Root-cause accuracy | 25% | 33% |
| Affected-service accuracy | 58% | 67% |
| Correct fix proposed | 42% | 33% |
| Citation validity | 100% | 90% |
| Completed runs | 75% | 83% |
| Average steps | 1.2 | 11.5 |
| Average latency | 25.4 s | 162.4 s |
| Input tokens | 50,405 | 525,073 |
| Output tokens | 4,315 | 30,785 |
| Cost | n/a | n/a |

## Baseline, per scenario

| Scenario | Expected | Predicted | Root cause | Fix | Citations | Steps | Time |
|---|---|---|---|---|---:|---:|---:|
| drill-3a7c | bad_deployment / payments | no report (failed) | wrong | wrong | 0/0 | 2 | 38 s |
| drill-91de | memory_leak / orders | memory_leak / orders | correct | wrong | 6/6 | 1 | 23 s |
| drill-c05b | db_connection_exhaustion / inventory | db_connection_exhaustion / orders | wrong | wrong | 5/5 | 1 | 24 s |
| drill-7f18 | slow_query / orders | slow_query / orders | correct | correct | 2/2 | 1 | 16 s |
| drill-e2b9 | expired_credential / payments | bad_configuration / payments | wrong | correct | 2/2 | 1 | 14 s |
| drill-46f0 | dependency_timeout / payments | dependency_timeout / gateway | wrong | correct | 6/6 | 1 | 29 s |
| drill-b83d | bad_configuration / gateway | traffic_surge / gateway | wrong | wrong | 4/4 | 1 | 24 s |
| drill-58aa | traffic_surge / auth | no report (failed) | wrong | wrong | 0/0 | 2 | 43 s |
| drill-0d64 | expired_credential / auth | bad_configuration / auth | wrong | correct | 2/2 | 1 | 16 s |
| drill-a971 | slow_query / inventory | slow_query / inventory | correct | correct | 6/6 | 1 | 30 s |
| drill-d23e | bad_configuration / orders | dependency_timeout / orders | wrong | wrong | 6/6 | 1 | 25 s |
| drill-1b95 | bad_deployment / inventory | no report (failed) | wrong | wrong | 0/0 | 2 | 23 s |

## Agent, per scenario

| Scenario | Expected | Predicted | Root cause | Fix | Citations | Steps | Time |
|---|---|---|---|---|---:|---:|---:|
| drill-3a7c | bad_deployment / payments | bad_deployment / payments | correct | correct | 2/2 | 12 | 48 s |
| drill-91de | memory_leak / orders | memory_leak / orders | correct | correct | 3/3 | 8 | 85 s |
| drill-c05b | db_connection_exhaustion / inventory | traffic_surge / inventory | wrong | wrong | 4/4 | 11 | 48 s |
| drill-7f18 | slow_query / orders | traffic_surge / orders | wrong | wrong | 4/4 | 13 | 46 s |
| drill-e2b9 | expired_credential / payments | bad_deployment / payments | wrong | wrong | 2/2 | 6 | 62 s |
| drill-46f0 | dependency_timeout / payments | traffic_surge / gateway | wrong | wrong | 4/7 | 7 | 117 s |
| drill-b83d | bad_configuration / gateway | traffic_surge / orders | wrong | wrong | 3/3 | 13 | 65 s |
| drill-58aa | traffic_surge / auth | bad_deployment / auth | wrong | wrong | 2/2 | 13 | 48 s |
| drill-0d64 | expired_credential / auth | expired_credential / auth | correct | correct | 2/2 | 14 | 232 s |
| drill-a971 | slow_query / inventory | no report (inconclusive) | wrong | wrong | 0/0 | 14 | 1081 s |
| drill-d23e | bad_configuration / orders | no report (inconclusive) | wrong | wrong | 0/0 | 14 | 57 s |
| drill-1b95 | bad_deployment / inventory | bad_deployment / inventory | correct | correct | 2/2 | 13 | 59 s |

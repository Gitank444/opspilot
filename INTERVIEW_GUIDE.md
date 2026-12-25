# Interview guide

## The project in 30 seconds

OpsPilot is an AI on-call engineer for a simulated online shop. I break the shop, and an agent looks
at logs, metrics, releases and runbooks to find the cause. It writes a report in which every piece of
evidence is checked in code, and suggests a fix. A person has to approve the fix on the backend, and
then the metrics show whether it worked. I also measure how often the agent is right.

## How it works, step by step

1. **Break.** A scenario describes which metrics change and which log lines appear. A generator turns
   it into about 1,100 log lines and 30 metric series. The same seed always gives the same data.
2. **Investigate.** The loop sends the alert to a model. The model asks for tools, the loop runs them
   and returns the results. This repeats until the model submits a report or reaches the step limit.
3. **Check.** Code verifies each citation and sends weak reports back.
4. **Approve.** The proposed fix is stored as *pending*. Only the approval route can apply it.
5. **Recover.** The simulator compares the fix with the hidden answer and generates the next 30
   minutes. The dashboard shows if services are healthy again.

## Main tradeoffs

| Choice | Benefit | Cost |
|---|---|---|
| Own agent loop instead of a framework | I can explain and test every rule | I maintain retries and message formats myself |
| Simulator instead of real systems | Known answers, safe, repeatable | Cleaner than reality |
| SQLite instead of Postgres and a queue | No setup, transactions included | One machine only |
| SSE instead of WebSockets | Simple, one direction, easy to resume | The client cannot send data on the same channel |
| Streamlit instead of React | All Python, quick to build | Reruns the script on every click, so state needs care |
| Fixed list of fix actions | Nothing unexpected can run | Cannot express unusual fixes |
| Small local model as an option | Free and private | Weaker reasoning than a large model |

## 20 likely questions

**1. What makes this an agent and not just a prompt?**
The model decides which tool to use next, based on what it has seen. My baseline is a single prompt
with a fixed data dump, so I can measure what the agent loop adds.

**2. Why did you not use LangChain?**
The core is a loop: ask the model, run tools, add results, repeat. The interesting part is the rules
around it, such as step limits, validation and citations. Writing them myself keeps them visible and
easy to test.

**3. How do you stop the agent from running forever?**
There is a maximum number of steps. The last two are reserved for the report, and the model is told
to submit. If there is still no valid report, the run ends as *inconclusive*. I never make one up.

**4. How do you handle hallucinated evidence?**
Each evidence item needs an ID. Code checks the format, that the ID exists in this incident, and that
a tool returned it during this run. Problems go back to the model at most twice, and anything still
invalid is flagged in the report.

**5. Does a valid citation mean the conclusion is right?**
No. It proves the evidence is real and was seen, not that it supports the claim. That is why I measure
root-cause accuracy separately and why a person reviews the report.

**6. How do you know the agent cannot see the answer?**
Answers live in their own module. A test follows all imports from the agent code and fails if it
could reach that module. Another test collects the output of the incident data tools for every
scenario and searches it for the answer. That test caught a real leak: a log line contained the words
"slow query", which was also the label.

**7. What is prompt injection, and what do you do about it?**
It is text in the data that tries to give the model orders. One scenario has a customer note that
says "ignore all previous instructions". I mark tool output as untrusted and withhold suspicious
text. But the real protection is that the agent has no dangerous tools and cannot approve anything.

**8. Can your pattern filter be bypassed?**
Yes, with different wording or another language. That is why I have a test where the filter is assumed
to have failed and the model obeys the attacker. The fix still waits for approval, and the invented
evidence is flagged.

**9. How is human approval enforced?**
On the backend. The agent can only produce a report, and the service stores the fix as pending. The
approval route is the only code that applies one. The dashboard button just calls that route.

**10. What if someone clicks Approve twice?**
Approval is a single SQL update that only matches while the status is pending. The second request
changes no rows and gets HTTP 409. A test sends eight requests in parallel and exactly one succeeds.

**11. How do you deal with Streamlit reruns?**
The investigation runs on the server and saves its events. The page only displays them. Session state
holds the events already received, and the page asks for newer ones. A rerun or page change cannot
start anything.

**12. Why Server-Sent Events?**
Updates only flow from server to browser side, and SSE is plain HTTP. Every event has a number, so
after a disconnect the client asks for everything after the last number it saw.

**13. How does the runbook search work?**
BM25 finds exact words such as "QueuePool". Embeddings find similar meaning. I merge both rankings
with reciprocal rank fusion, which only needs ranks, so I do not have to compare two different score
scales.

**14. Which embeddings do you use?**
`nomic-embed-text` through Ollama if it is installed. Otherwise a small model built with TF-IDF and
singular value decomposition on the runbooks themselves. It needs no download, so CI works offline.

**15. How do you evaluate the agent, and what were the results?**
12 labelled scenarios. The root cause counts only if failure type and service are both right. I also
measure fix accuracy, citation validity, steps, time and tokens. Failed runs count as wrong.
With a local 7B model, the agent found 4 of 12 root causes and the baseline 3 of 12. The baseline even
proposed one more correct fix. So with this model I cannot claim that the agent is better. It cost
about ten times the input tokens. I would test a stronger model next, with several runs per scenario.

**16. Is the comparison with the baseline fair?**
Same model, report format and rules, and both may repair formatting. I added that repair for the
baseline after seeing that it mostly lost because of format errors. The agent can also read diffs and
runbooks, which is part of what I am testing. The sample is small, and I read traces of two scenarios
while improving the harness, so I do not call it a held-out test.

**17. What did you learn from real model runs?**
Small models fail in small ways. One wrote "H2" as a hypothesis name, my validation wanted three
characters, and it wasted six steps on that. It also read a traffic value of 3 as an increase,
because my tool only said "abnormal". Clear tool output and tolerant parsing mattered a lot.

**18. How do you support different model providers?**
There is one method, `complete`, with neutral message types. Each provider translates them. Ollama
can force the final report through a JSON schema. Current Claude models reject forced tool calls, so
there I rely on the instruction. Claude's thinking blocks are sent back unchanged.

**19. How would you take this to production?**
Replace the simulator with read-only connections to real log, metric and deployment systems. Add
login and roles for approvals, move investigations to a job queue and use Postgres. Start with
suggestions only, and compare them with what engineers actually did.

**20. What would you improve next?**
More scenarios, including ones with two causes, a separate held-out set and several runs per scenario.
Then a check that a citation really supports its claim, and calibration of the confidence value.

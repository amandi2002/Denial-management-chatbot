# Interview prep: Denial Management Copilot

Role: Technical Lead, AI and Application Development.

Everything here was checked against the code and against runs on this laptop on 17 Dec 2026. Where something was not built or not measured, it says so. Do not quote those items as done.

Contents:

1. [Current state](#1-current-state)
2. [Starting the demo](#2-starting-the-demo)
3. [The pitch](#3-the-pitch)
4. [Demo runbook](#4-demo-runbook)
5. [Architecture and the decisions to defend](#5-architecture-and-the-decisions-to-defend)
6. [What I found wrong, what I changed, and the evidence](#6-what-i-found-wrong-what-i-changed-and-the-evidence)
7. [How the project maps to the role](#7-how-the-project-maps-to-the-role)
8. [Questions and answers](#8-questions-and-answers)
9. [Known weaknesses](#9-known-weaknesses)
10. [Things not to say](#10-things-not-to-say)
11. [Domain glossary](#11-domain-glossary)

Companion documents: [architecture.md](architecture.md) (design and methods), [SECURITY.md](SECURITY.md) (threat model), [DEPLOYMENT.md](DEPLOYMENT.md) (run and scale), [evaluation_report.md](evaluation_report.md) (measured results).

---

## 1. Current state

| Area | State on 17 Dec 2026 |
|---|---|
| Run | `start.cmd` starts both servers and waits until healthy |
| Backend tests | 114 passed, offline |
| Static checks | `ruff`, `bandit`, `pip-audit`, `npm audit` all clean |
| Chat model | `qwen3.5:4b`, answering through the real pipeline |
| Embeddings | `bge-m3`, 1,024 dimensions, 24 passages embedded |
| Evaluation | 33 labelled synthetic cases, run with the real model |
| Knowledge base | 12 synthetic document versions. No real payer, CMS or X12 content |
| Code tables | 35 unverified development-sample records. No official list |
| Source registry | 37 sources: 33 `unknown` licence, 1 `blocked`, 2 `manual`, 1 `permitted` (synthetic) |

### Measured results

Hardware: Intel i7-10510U (4 cores, 8 threads), 16 GB RAM, no GPU.

| Measurement | Value |
|---|---|
| Cases answered by the model | 32 of 33 (one case tests the no-model fallback on purpose) |
| Answers with a quote-verified "supported" root cause | 14 of 32 in the full run; at most 13 after the abstention fix below |
| Same 12 cases, earlier pipeline against current | 0 supported before, 5 after |
| Time per model answer | median 104 s, slowest 172 s |
| Same 10 uncontended cases, earlier against current | median 119 s before, 101 s after |
| Output | median 428 tokens at a median 6.1 tokens per second |
| Invalid JSON or repair attempts | 0 |
| Citations the validator had to remove | 0 |
| Root causes the validator downgraded | 13 |
| Stated deadlines traceable to the cited passage | 8 of 8 |
| Expected source retrieved | 17 of 17 |
| Wrong-payer, wrong-plan or wrong-date document cited | 0 of 13 checks |
| Abstention when expected | 0 of 4 in the full run; 4 of 4 after the fix, on a re-run of those four cases |
| Passages shown that come from an expected document (model off) | 36 of 60 before the relevance floors, 42 of 52 after |
| Identical question asked again | served from the draft cache; see the demo runbook |
| Test suite | 114 passed, offline |

Two things to say about these numbers without being asked:

- **The model run found a defect.** With the model on, the system answered `partial` in three cases where it should have said `insufficient_evidence`, and marked a cause "supported" where two sources disagreed. The earlier report showed 4 of 4 on abstention only because that run had the model off. I fixed the rule, added two tests that fail on the old code, and re-ran those four cases: 4 of 4. The other 29 cases were not re-run after the fix.
- **"Supported" is not "correct".** It means the model quoted the policy word for word and the server found the quote. The validator still downgraded 13 over-claims in 32 answers.

### Not built, not measured

- No real documents have been ingested. Chunking, table extraction and the relevance floors are untested on real PDFs.
- No cloud deployment. No Docker build (Docker is not installed here). No PostgreSQL or SQL Server run.
- The CI workflow file exists and every step passes locally; it has never run on GitHub.
- No user study. There is no data on time saved or appeal outcomes.
- Evaluation labels are the developer's own.
- Peak memory with the model loaded, and behaviour with more than one user, were not measured.

---

## 2. Starting the demo

```text
start.cmd               start backend and frontend
start.cmd --status      what is running; are the models installed
start.cmd --restart     stop this app if it is already running, then start
stop.cmd                stop both
```

Open <http://127.0.0.1:5173>.

Three things used to make the project look broken. All three are fixed, and each is a small story about operability:

| What happened | Root cause | Fix |
|---|---|---|
| "running scripts is disabled on this system" | Windows PowerShell policy is `Restricted`; every documented command was a `.ps1` file | A Python launcher called by `start.cmd`; no policy change needed |
| `[Errno 10048]` on port 8000, "Port 5173 is already in use" | An earlier copy was still running with no visible window | The launcher reports what holds the port, offers `--restart`, and only ever stops this application's own processes |
| Embedding marked all 12 documents `failed` with the single word `RuntimeError` | Embedded Qdrant allows one process per folder; the CLI was a second process; the error handler kept only the class name | The CLI detects the running backend, stores documents, and asks the backend to embed. The full error text is now stored and printed |

---

## 3. The pitch

**30 seconds.** Denial analysts spend their time decoding remittance codes and finding the payer policy that applied on the date of service. This tool does that lookup on their own machine and shows its evidence. Codes come from versioned tables. Dates and amounts come from code. A local language model writes only a short explanation, under a schema that lets it cite nothing but the retrieved passages, and the server checks every claim against the text before the analyst sees it. Nothing is ever submitted.

**Two minutes.** Add:

- The model is the least trusted component, so it has the smallest job. It produces a small draft. The server builds everything else, including code meanings, citations, the deadline and the status.
- Retrieval filters before it ranks. A policy for the wrong payer, plan or date is never a candidate, so it cannot be cited.
- "Supported" means the model quoted the source word for word and the server found that quote in the passage. Anything less is labelled "possible" or "unknown".
- A deadline is asserted only when a cited passage states the rule. The date is arithmetic.
- "Insufficient evidence" is a normal outcome. If the historical policy version is not indexed, the tool says so and does not use the current one.
- It runs on a laptop CPU with a 4-billion-parameter model. That constraint shaped the design: narrow evidence, a bounded output schema, a single generation queue, a cache, and a deterministic fallback.
- I measured it, found real defects, fixed them and measured again. Section 6 has the before and after.
- It is a decision-support MVP on synthetic data. It is not validated for patient data and I make no compliance claim.

---

## 4. Demo runbook

### Before the interview

1. `start.cmd`, then open the UI.
2. Settings: every component should be `ok` except code tables, which are `degraded` because only the development sample is loaded. That is correct and worth pointing out.
3. Ask one question in advance. A model answer takes one to two minutes on this CPU, so have one on screen.
4. Close memory-heavy applications.

### Demo cases in the worklist

| Claim | Payer and plan | Service date | Codes | What it shows |
|---|---|---|---|---|
| SYN-DEMO-0001 | Lone Star Synthetic Health, Commercial PPO | 2026-02-04 | CO-197, N54 | Authorization denial, version selection, quote-verified cause, traceable deadline |
| SYN-DEMO-0002 | Lone Star Synthetic Health, Commercial PPO | 2025-10-14 | CO-50 | Medical necessity |
| SYN-DEMO-0003 | Lone Star Synthetic Health, Commercial PPO | 2026-02-11 | CO-45, PR-2, CO-236 with M80 | Bundling; routine CO-45 and PR-2 are not treated as the denial |
| SYN-DEMO-0004 | Gulf Coast Synthetic Care, Commercial HMO | 2026-03-01 | Rejection A7:562 | Clearinghouse rejection, so appeal is not the pathway |

### Suggested flow (about ten minutes)

1. **Worklist, open SYN-DEMO-0001.** Facts are tagged verified or user-reported.
2. **Ask "Why was this claim denied and what should I do next?"** While it runs, explain the stage list, the elapsed clock and the token counter. Say why text is not streamed: unvalidated claims would be on screen.
3. **Answer card.** Status badge. Code table marked "unverified dev sample". Root cause with its evidence status and citation chip.
4. **Evidence.** "Relied on" lists only the passages a root cause, action or deadline cites, each tagged with how it was found (keyword, exact code, semantic). "Also retrieved, not relied on" is collapsed below.
5. **Deadline.** 2026-07-08, with the quoted sentence "A provider may request an appeal within 120 days of the date of the remittance advice", the policy number, page and section. Say: the date is arithmetic; the rule is only used because that passage states it.
6. **Excluded sources.** Expand it. Wrong payer, wrong plan, future-effective, retired, licence not confirmed, superseded version, one passage quarantined for instruction-like text. This is the strongest single screen.
7. **Validation notes.** What the server checked or changed.
8. **Ask the same question again.** It returns in under a second, labelled "reused draft". Explain the cache key.
9. **Case detail.** Generate an appeal draft. Show the `[PLACEHOLDER]` fields. Approve it; it locks.
10. **Abstention.** Open SYN-DEMO-0004 or start a case with no payer. The system declines to assert a cause.
11. **Review & audit.** Click "Verify integrity".
12. **Settings.** The observed-quality card: status mix, latency, what the validator did.
13. **Knowledge base.** Every real source is BLOCKED pending licence review. Say why.

### If something goes wrong live

- A long wait is normal. Say so before clicking.
- If the model call fails, the card still appears, labelled "deterministic summary (model not used)", with the reason in validation notes. That is the fallback working.
- `start.cmd --status` tells you in five seconds what is and is not running.

---

## 5. Architecture and the decisions to defend

```text
Analyst UI (React, TypeScript)
        |  /api, server-sent events
HTTP guard: host allowlist, origin check, optional token, rate limit, size cap
        |
FastAPI routers -> services
        +--> exact code lookup            rules/codes.py
        +--> deterministic claim checks   rules/claim_checks.py
        +--> hybrid retrieval             retrieval/hybrid.py
        |      filter: licence, payer, plan, jurisdiction, claim type, version in force
        |      rank:   BM25 + exact-code overlap + bge-m3 vectors, fused with RRF
        |      floor:  weakly related passages left out; deadline passage pinned
        +--> deadline                     rule in metadata + stating passage + date arithmetic
        +--> Ollama qwen3.5:4b            JSON schema with a citation enum; streamed; queued; cached
        +--> validator                    quote check, attribution, scope, novel identifiers
        +--> server assembles response -> analyst review -> hash-chained audit
```

| Decision | Why | Cost |
|---|---|---|
| Model writes a draft; server builds the response | A 4B model makes its mistakes in exact fields | Parts of the answer are templated |
| Filter for applicability before ranking | A wrong-payer or wrong-date policy can never be cited | A document with missing metadata is excluded |
| Hybrid retrieval fused with RRF | Codes need exact match; criteria need semantic match; RRF needs no tuning data | Three indexes to keep in step |
| Relevance floors | "Applicable to the claim" is not "relevant to the question" | Thresholds tuned on a small corpus |
| Citation enum in the decoding schema | An invented citation cannot be generated at all | Schema is rebuilt per request |
| Field order: quote, then source, then status | The model commits to evidence before it claims support | Slightly more output tokens |
| "Supported" needs a verbatim quote | A citation being present does not prove support | Some true causes stay "possible" |
| Deadline needs a passage that states it | The most expensive error must be traceable to text | Metadata-only rules give no date |
| Output budget in the schema | Output tokens are the slow part on CPU; truncated JSON is invalid | At most two root causes and two model actions |
| One generation slot, with a queue | A CPU model serves serially; a second call only slows both | Requests wait |
| Draft cache keyed by prompt hash | Reviewers repeat questions; identical input should not cost two minutes | Derived case data to delete with the case |
| Local 4B model | No claim data leaves the machine; no API cost | One to two minutes per answer |
| Two stores | One case's attachment cannot become evidence for another | Two retrieval paths |
| Licence-gated registry | Code lists and payer manuals carry terms | The knowledge base starts almost empty |
| Hand-written pipeline | Every step is readable and testable; I see the exact prompt | More code to maintain |
| SQLite and embedded Qdrant | Nothing to install | One process, one user |
| Token optional on loopback, mandatory off it | No friction locally; no accidental exposure | No per-user identity yet |

The full version, with "revisit when", is in [architecture.md](architecture.md#10-decision-record).

---

## 6. What I found wrong, what I changed, and the evidence

This is the tech-lead story: measure, find the defect, fix the cause, add a test that fails without the fix, measure again.

| # | What I observed | Root cause | Change | Evidence |
|---|---|---|---|---|
| 1 | A stated deadline cited two passages, neither of which contained the "120 days" sentence. The model's summary said no deadline was stated | The rule came from metadata; the citation was whichever passages of that document happened to rank; the model never saw the stating passage | The stating passage is pinned into the evidence; a date is asserted only if a passage of the same version states the days; the response carries the quoted sentence; the model is given the computed deadline as a fact | `test_deadline_cites_the_passage_that_states_it`; in the model run, 8 of 8 stated deadlines were traceable to the cited passage and none was contradicted by the model's text |
| 2 | In every real run the model marked a root cause "supported" with no citation, and the validator downgraded it. No answer ever reached "supported" | Nothing forced the model to pick a source, and it was asked for the status before the quote | Citation enum in the schema; field order quote, source, status; the server attaches the passage a verbatim quote came from | Same 12 cases with the real model: 0 answers reached "supported" before, 5 after. Full run: 14 of 32. The model cited correctly on its own in every case, so the server never had to attach a citation; it still downgraded 13 over-claims |
| 3 | An authorization question showed a duplicate-claims bulletin and a medical-necessity scope paragraph as evidence | With 13 eligible passages and a candidate depth of 16, every passage was in every ranked list; relevant and irrelevant similarity scores overlapped | Depth scales with the pool; per-retriever floors; fused-score floor | Deterministic layer, labelled cases: 36 of 60 passages shown were from an expected document before, 42 of 52 after; recall unchanged at 17 of 17 |
| 4 | The first run with the new field order produced 738 output tokens against a 768 limit | Required fields and quotes increased output; nothing bounded the worst case | Per-request schema caps list sizes and string lengths; documentation lists left to the rule templates | Median 428 output tokens across the full run; no truncated or invalid JSON in 32 answers |
| 5 | A repeated question cost another two minutes | No reuse | Draft cache keyed by SHA-256 of model, options, prompts and schema; re-validated; labelled; deleted with the case | `test_identical_request_is_served_from_cache_and_revalidated` |
| 6 | Two concurrent generations: one took 200 s, the other hit the 300 s timeout and fell back | CPU inference is serial; concurrency doubled latency for both | One generation slot with a bounded queue; the UI shows "queued" | `test_second_request_queues_then_gives_up_cleanly` |
| 7 | The timeout only applied to the first byte | Non-streaming call | Streaming with a total-generation deadline; token counter in the UI | `test_streaming_client_enforces_total_timeout_and_releases_slot` |
| 8 | A local API with no origin or host checks | Loopback binding does not stop a web page in the same browser | Host allowlist, origin and fetch-metadata checks, optional token, rate limit, size cap, security headers | Six middleware tests; verified live: foreign `Host` 400, foreign `Origin` 403 |
| 9 | Audit rows could be edited silently | Plain table | SHA-256 hash chain and a verify endpoint | `test_audit_chain_detects_edits_and_deletions` |
| 10 | Embedding failed with no reason; CLI and server fought over the index | Single-process index; error handler kept only the class name | CLI cooperates with the running backend; full error stored; BM25 index notices imports from another process | Verified live: `reindex` from the CLI while the server runs |
| 11 | Config keys in `settings.yaml` (`max_repair_attempts`, `think`) were not read | Hard-coded values | Both are now read | Covered by the client and pipeline tests |
| 12 | Any five-digit number in chat was treated as a procedure code | Loose pattern | Amounts and decimals excluded | `test_amounts_are_not_read_as_procedure_codes` |
| 13 | `/api/models` and `/api/health` disagreed on whether `bge-m3:latest` counts as installed | Two different match rules | One shared rule | Existing health tests |
| 14 | Staleness compared local time with a UTC timestamp | Mixed clocks | UTC in both places | — |
| 15 | No lint, static analysis or dependency audit | None configured | `ruff`, `bandit`, `pip-audit`, `npm audit`, CI workflow; 60 lint findings fixed | All four run clean locally |
| 16 | With the model on, the system did not abstain: `partial` with no applicable payer policy, and a "supported" cause where two sources conflicted | The status rule trusted the existence of a model draft; a verbatim quote from one of two conflicting documents passed the quote check; an internal SOP could "support" a cause | No policy evidence gives `insufficient_evidence`; conflict or stale sources lower "supported" to "possible"; an SOP cannot support a root cause | Model run: abstention 0 of 4 before, 4 of 4 on re-run. Two new tests that fail on the old code |

I also checked that the new tests are real: on a throwaway copy of the code I removed seven controls one at a time (deadline pinning, origin check, host allowlist, quote attribution, cache lookup, chain verification, relevance floor). In each case the matching test failed.

---

## 7. How the project maps to the role

Be exact about what this project shows and what it does not.

| The role asks for | What this project shows | What it does not show |
|---|---|---|
| React, REST APIs, full stack | React 19 and TypeScript front end against a typed FastAPI REST API with server-sent events; a shared response contract in `types.ts` and Pydantic | A component library, global state management, automated UI tests |
| Python | The whole backend: layered FastAPI, SQLAlchemy, Alembic, pytest | — |
| Spring Boot | Nothing. There is no Java here | Speak from your own Spring experience. The structure maps directly if asked: routers ↔ controllers, `services/` ↔ `@Service`, SQLAlchemy models and session ↔ JPA entities and repositories, Pydantic ↔ Bean Validation, FastAPI `Depends` and the `Runtime` adapter ↔ dependency injection, the ASGI guard ↔ a security filter chain, Alembic ↔ Flyway |
| Generative AI, LLM integration, locally hosted models | Local model through Ollama; retrieval-augmented generation; constrained decoding; output validation; evaluation with the real model; measured latency and token throughput | Fine-tuning; GPU serving; serving more than one user |
| Architecture, standards, design patterns | Layered backend, ports and adapters for the AI runtime, a decision record with trade-offs, a threat model | — |
| AI-assisted development tools | `CLAUDE.md` is the written specification the build followed: scope, constraints, architecture, acceptance criteria. See the question on this in section 8 | — |
| SQL Server, Azure, AWS | SQLAlchemy models and migrations that are not tied to SQLite; a written deployment design with Azure and AWS service choices | Any run against SQL Server; any cloud deployment |
| CI/CD, DevSecOps, secure coding | A CI workflow with tests, lint, static security analysis, dependency audits and a secret scan; every step run locally | The workflow running on a hosted runner; a deployment pipeline |
| Responsible AI | Mandatory human review, abstention, evidence transparency, no stored reasoning, labelled uncertainty, licence gating, PHI guard | A bias or fairness assessment; a formal model risk review |
| Mentoring, code review | The decision record and the "found, fixed, proved" table are the kind of artefacts a review produces | Evidence of leading a team; that has to come from your own history |

---

## 8. Questions and answers

### A. Product and domain

**What problem does this solve?**
A denial arrives as a group code, a reason code and remark codes. The analyst has to work out what they mean, why this claim got them, which policy applied on the date of service, and what to do next. That is slow lookup work, and a wrong plan or date is costly. The tool does the lookup, shows the evidence and leaves the decision with the analyst.

**Why decision support and not automation?**
A wrong appeal, modifier or patient balance has financial and compliance consequences. The response model forces `review_required` to true. The validator removes any model action that adds a modifier, changes a code, writes off a balance, bills the patient or submits anything.

**Rejection versus denial: why does the system care?**
A clearinghouse rejection was never adjudicated, so there is nothing to appeal; it needs correction and resubmission. `classify_denial_type` separates rejection, reversal, full denial, partial payment and paid, and for a rejection sets appeal eligibility to `not_supported`.

**Why isn't the reason code enough to state the root cause?**
The same code has several causes. CO-197 can mean no authorization was obtained, or one was obtained and not reported, or the units did not match. The code-to-category mapping produces candidates and labels them as hypotheses.

**What is out of scope?**
Submitting anything. Payer portal logins. Contracted fee-schedule lookups. Real patient information. Multi-user access. A TR3-validated 835 implementation.

### B. Architecture

**Walk me through one request.**
HTTP guard. Case facts from the database. Exact code lookup. Deterministic checks. Applicability filter, then ranking, then relevance floors. Deadline passage pinned and deadline computed. One schema-constrained model call, or a cache hit. Validation. Server-side assembly. If the model is unavailable, the same answer without the model's draft. Code: `run_copilot` in `services/copilot.py`.

**Why a hand-written pipeline and not LangChain or LlamaIndex?**
The hard parts are applicability filtering and output validation, which are domain rules a framework does not supply. A framework would add dependencies and put abstraction between me and the prompt. In a regulated domain I want to read exactly what the model receives. The pipeline is one file.

**What does the model decide?**
A summary, up to two candidate root causes with a quote and an evidence status, up to two missing items, up to two extra actions, and an appeal-eligibility opinion. It does not produce code meanings, citations, the deadline, the status or the review flag.

**How is the backend structured?**
Layers: `api` (HTTP only), `services` (use cases), `rules`, `retrieval`, `llm`, `ingestion`, `security`, `db`. Dependencies point down. The AI runtime is behind three interfaces (`llm`, `embedder`, `vector_store`) that tests replace with fakes.

**Why SQLite and embedded Qdrant?**
Single user, nothing to install. The models are portable and migrations exist. The embedded index has a real cost, one process at a time, which I hit and handled (section 6, row 10).

**How does streaming work?**
`POST /api/chat/stream` runs the pipeline in a worker thread that pushes events to a queue: case, codes, rules, retrieval, generating, token counts, validating, done. The response is server-sent events. Token counts are streamed; token text is not.

### C. Retrieval

**Why hybrid?**
A code such as 64483 or a policy number must match exactly, which vectors do badly. Paraphrased criteria need semantic matching, which BM25 does badly. Three lists: BM25, exact-code overlap, dense.

**Why reciprocal rank fusion?**
The three scores are on different scales. RRF uses rank only, so there is nothing to normalise and no training data is needed.

**Why filter before ranking?**
If a wrong-payer policy is a candidate, a strong text match can rank it first and the model will cite it. Filtering first makes that impossible by construction. The dense query is also filtered to the eligible passage IDs.

**How is date applicability decided?**
Per document, the latest version with `effective_from` on or before the service date and `effective_to` on or after it. If none was in force, every version is excluded with a reason and nothing is substituted.

**What are the relevance floors and how were they set?**
Depth is a third of the eligible pool, minimum three. A BM25 score must reach 20% of the best; a dense score must be within 0.12 of the best; a fused score must reach 50% of the best. I set them after printing every retriever's scores for the labelled cases. They are relative, not absolute, because I have no labelled data to calibrate an absolute threshold. That inspection used held-out cases too, so retrieval numbers on the held-out split are tuned-on, and the report says so.

**Why no reranker?**
A cross-encoder would add seconds on a CPU that already needs a minute, and it is not available through Ollama. It is the first thing to add with a GPU and real documents.

**How are conflicting sources handled?**
Two applicable plan documents for the same payer and topic are both listed and the status becomes `needs_review`. The newer one is never picked automatically. The check is on metadata, not meaning.

### D. The language model

**Why a local 4B model?**
The data is claim data, so the starting constraint was that nothing leaves the machine and nothing needs a paid API. Startup refuses a non-loopback model URL. A small model is acceptable because it is not asked to know anything; it restates evidence it is given.

**How do you get valid JSON from a small model?**
Ollama's `format` parameter takes a JSON Schema and restricts sampling to it. The output is then parsed with Pydantic. One repair call on failure, then the deterministic fallback.

**What is constrained decoding buying you beyond valid JSON?**
Three things. The citation field is an enum of this request's evidence refs, so a made-up citation cannot be produced. Field order is generation order, so the model writes its quote and source before its status. And length caps bound the worst-case output so it fits the token limit.

**How do you control hallucination?**
- Facts the model must not invent are never asked of it: codes, dates, amounts, deadlines.
- It can only cite passages that exist.
- "Supported" needs a quote of at least 16 characters found word for word in a cited policy passage.
- Any code, date or amount in its text that was not in the prompt is flagged and the answer becomes `needs_review`.
- Out-of-scope actions are removed.
- Everything is reviewed by a person.

**Is a verbatim quote proof?**
No. It proves the words are in the source. It does not prove they entail the claim. That is the stated reason for mandatory review. An entailment check is the next step, and I would measure it before trusting it.

**Why did you add server-side citation attribution? Isn't that the server doing the model's job?**
The model was writing a correct verbatim quote and forgetting the reference. Finding which passage contains an exact string is a deterministic lookup, not a judgement. It cannot create support that is not there.

**Why temperature 0.1, a fixed seed and thinking off?**
Low temperature and a seed for repeatable output, which makes evaluation and caching meaningful. Thinking is off so no chain of thought is requested, stored or shown.

**Why not fine-tune?**
Policies change quarterly. Retrieval handles change; weights do not. Fine-tuning before retrieval and evaluation are stable hides retrieval faults.

**Does the model see conversation history?**
No. Each turn rebuilds the prompt from current case facts and re-runs retrieval. A changed fact cannot be contradicted by an old answer. The cost is that a follow-up has no memory of the previous turn.

**How would you move to a larger or hosted model?**
Change `OLLAMA_CHAT_MODEL`, or write one adapter that implements `chat_json`. Then re-run the evaluation and re-check the context and output budgets. A hosted model also needs a data-processing agreement and the `ALLOW_EXTERNAL_LLM` switch, which is off by default for that reason.

### E. Efficiency

**Where does the time go?**
In generation. Rules and retrieval take tens of milliseconds. Output runs at roughly six tokens per second on this CPU, so output length is the lever.

**What did you do about it?**
Bounded the output in the schema. Kept the model loaded with `keep_alive`. One generation slot so requests do not slow each other. A cache for identical requests. A static system prompt so the runtime can reuse its prefix. Streaming so the timeout covers the whole generation.

**Is the cache safe?**
The key is a hash of the model, its options, both prompts and the schema. The user prompt contains every case fact and the full evidence text, so any change gives a different key. A cached draft is re-validated on every use, labelled in the UI, expires after 72 hours and is deleted with its case. Failed generations are never cached.

**What breaks at 10,000 documents?**
The applicability filter loads every version into Python; the dense filter passes a list of IDs; BM25 is rebuilt in memory. The fix is to push the filter into SQL and into indexed Qdrant payload fields, and move keyword search to a real engine. Listed in [DEPLOYMENT.md](DEPLOYMENT.md).

**What breaks with 50 users?**
One CPU model serves one generation at a time. It needs a GPU model server, a job queue with workers, a server database, a Qdrant server and sign-in.

### F. Deterministic rules

**How is a deadline computed?**
All of these must hold: the rule is declared on an applicable, non-stale governing document in the evidence; its scope covers this denial category; a passage of that same version, in the evidence, states the same number of days; sources do not disagree; the trigger date is on the case. Then it is date arithmetic. Otherwise there is no date and a reason.

**How do the NCCI and MUE checks work?**
Line pairs on the same date are looked up in the procedure-to-procedure table for the provider category and date. Units are compared with the MUE value in force. The finding states the modifier indicator and that a modifier must never be added only to bypass an edit. For a payer other than Original Medicare it adds that the payer's use of NCCI must be confirmed.

**Is the appeal letter written by the model?**
No. It is a template filled from case fields. Anything not on the case is a bracketed placeholder. Only "supported" root causes form the basis, each with its quoted passage. Approved drafts lock.

### G. Security and responsible AI

**It only listens on localhost. Why does it need an HTTP guard?**
Because the analyst's browser is also on localhost. A page on any website can send requests to `127.0.0.1:8000`. DNS rebinding lets it read responses; a multipart form post needs no CORS preflight at all. So the API checks the `Host` header against an allowlist and refuses unsafe requests with a foreign `Origin` or `Sec-Fetch-Site: cross-site`.

**What about authentication?**
An optional bearer token, compared in constant time. On loopback it is off by default so a single local user has no friction. The app refuses to start on a non-loopback address without one. It is one shared token, not user identity; sign-in and roles are the first production item.

**Is this HIPAA compliant?**
No, and I do not claim it. Local inference is not compliance. The environment is set for synthetic data. Real data needs sign-in, roles, TLS, encryption at rest, a retention policy and an assessment by the organisation.

**How do you handle prompt injection?**
In documents: instruction-like passages are quarantined at ingestion; evidence is wrapped and declared untrusted; and the structural controls hold whatever the text says, because the model can only cite existing passages and its actions are filtered. In the question: it is framed as data and flagged. The detection is a pattern list and will miss novel phrasing; the structural controls are what I rely on.

**What makes the audit trail trustworthy?**
It stores identifiers and enumerated values only; free text is redacted. Each event stores a hash of its content and the previous event's hash, so an edit or a removed event breaks the chain, and an endpoint recomputes it. It is tamper-evident, not tamper-proof: someone who can rewrite the whole table can rebuild the chain, and removing the newest events is not detected. Production would write the head hash to an external store.

**What are your responsible-AI controls?**
Mandatory human review. Abstention as a normal outcome. Evidence shown with how it was found and what relied on it. Exclusions explained. Every validator change listed. No stored reasoning. Three plain confidence words and no percentages. Unverified reference data labelled in every answer. Licence gating on sources.

**How do you check dependencies and code?**
`ruff` with security rules, `bandit`, `pip-audit`, `npm audit`, pinned versions, and a secret scan in CI. All ran clean locally. The first lint pass found 60 issues; one was a late-binding closure in the 835 reader and one was an unchecked `zip` that could have misaligned vectors with passages.

### H. Testing and evaluation

**How is it tested?**
114 offline tests. The model is a scripted fake and the embedder is a deterministic hashing embedder, so the suite needs no GPU, no network and no Ollama, and runs in under a minute. That is what makes CI practical for an LLM application.

**How do you know the tests test anything?**
For the seven main controls I removed each one on a copy of the code and confirmed the matching test failed. For the two abstention tests I ran them against the code as it was before the fix and both failed.

**What is the evaluation set?**
33 labelled synthetic cases, 20 development and 13 held-out: wrong payer, wrong jurisdiction, future and retired policies, an unlicensed source, conflicting sources, an unknown code, a missing model, a rejection, prompt injection. Scoring is code against labels. The model does not grade itself.

**What are its limits?**
Labels are mine, not an analyst's. The corpus is synthetic and small. Retrieval thresholds were tuned with sight of the held-out cases. The citation-precision figure counts documents and treats unlabelled documents as wrong, so it is useful only as a before-and-after comparison.

**How would you evaluate answer quality properly?**
Have an RCM analyst label a sample for correctness of the cause and the action. Add an entailment check on quote and claim. Track analyst approve, edit and reject decisions over time; the Settings page already counts them.

### I. Leadership

**What were the biggest trade-offs?**
Precision over recall in what counts as "supported". Local over capable: a minute per answer for data that never leaves the machine. Simple over scalable in storage. Explicit over convenient: metadata is supplied at import, never inferred.

**Tell me about a bug you are glad you found.**
Two. The second is in section 6, row 16: the evaluation I had been quoting ran with the model off, and when I ran it with the model on, abstention failed four times out of four. The first was the deadline. The system showed a verified date and cited two passages, and neither contained the rule. Every existing test passed, because the evaluation only checked that the citation list was not empty. I found it by asking the demo a direct question and reading the cited text. The fix was structural, and I added an evaluation check that the cited passage must state the number of days.

**How would you take this to production?**
Licence review and real documents. Analyst-reviewed evaluation. Sign-in, roles, TLS, encryption. PostgreSQL or SQL Server and a Qdrant server. A GPU model server behind a queue. A privacy and security assessment. Then a pilot measured against the current process.

**How would you measure whether it helps?**
I have no outcome data, so I claim no improvement. In a pilot I would measure time per case, how often the analyst accepts or edits the suggested action, and appeal overturn rate against a baseline.

**How would you run a team on this?**
The decision record is the starting point for design review. CI gates every change on tests, lint, security scan and the deterministic evaluation. The model evaluation runs before any prompt, schema or model change is merged, with the before and after numbers in the pull request. New controls come with a test that fails without them.

**How did you use AI tools to build this?**
The design is mine. `CLAUDE.md` is the specification I wrote: scope, constraints, architecture, source catalogue, response contract, phases and acceptance criteria. That file is addressed to an AI coding assistant, so anyone who opens the repository will see how the implementation was produced. Be ready to say which parts you directed, what you reviewed and tested yourself, and to walk through any row of the tables in sections 5 and 6. The honest version is a strength for this role: it is spec-driven use of an assistant, with verification by tests, evaluation and measurement, which is what the role asks you to teach a team.

**What would you do differently?**
Get real documents sooner; the synthetic policies are short and clean. Run the model evaluation before writing any report. And have a domain expert label the evaluation set from the start.

---

## 9. Known weaknesses

Raise these yourself.

| Weakness | Detail | What I would do |
|---|---|---|
| Synthetic corpus | 24 short passages. Real PDFs, tables and scans are untested | Ingest licensed documents; re-tune chunking and floors |
| Verbatim quote is not entailment | The words exist in the source; whether they support the claim is not checked | Add and measure an entailment check; keep human review |
| Relevance floors tuned on little data, with sight of held-out cases | They may not transfer | Re-tune on real documents; add a reranker |
| Latency | One to two minutes per answer on CPU | GPU; the cache and budget only help at the margin |
| Evaluation labels are the developer's | No independent review | Analyst review; expand to 50 to 100 cases |
| No user identity or roles; no encryption at rest | Single shared token at most | OIDC, roles, encrypted storage |
| Injection and PHI detection are pattern lists | Novel phrasing and names pass | Rely on structural controls; approved de-identification process |
| Conflict detection is metadata-only | Contradictions inside text are not found | Topic-level comparison with review |
| Applicability always uses the service date | Administrative rules can turn on other dates | Per-rule trigger dates beyond deadlines |
| Money stored as floating point | Rounded to cents in the balance check | Fixed-point decimals |
| Follow-up questions have no memory | Each turn is independent | Carry a short, validated case summary, not raw chat |
| Not built: Docker image, cloud deployment, SQL Server or PostgreSQL run, CI on a hosted runner | Written, not exercised | Build and run them |
| The filter loads all versions in Python | Fine at 12, not at 10,000 | Push into SQL and Qdrant payload filters |

---

## 10. Things not to say

- That it is HIPAA compliant, certified, or ready for patient data.
- That real payer, CMS or X12 content is indexed. It is synthetic.
- That the code descriptions are official X12 wording. They are a development sample.
- That it has been deployed to Azure or AWS, containerised, or run on SQL Server. Those are designs.
- That the CI pipeline "runs". The file exists and its steps pass locally.
- That it improves overturn rates or saves a stated amount of time. Nothing has been measured with users.
- That "supported" means the claim is proven. It means the quote is in the source.
- That the project uses Spring Boot.

---

## 11. Domain glossary

| Term | Meaning |
|---|---|
| RCM | Revenue cycle management: getting a provider paid, from registration to final payment |
| Denial | A payer adjudicated the claim and refused all or part of the payment |
| Rejection | The claim failed front-end edits and was never adjudicated |
| 837 | The electronic claim (837P professional, 837I institutional) |
| 835 / ERA | Electronic remittance advice: what was paid, adjusted and why |
| 999, 277CA | Acknowledgements. 999 is syntax-level; 277CA reports claim acceptance or rejection |
| 270 / 271 | Eligibility inquiry and response |
| CARC | Claim Adjustment Reason Code. Why an amount was adjusted |
| RARC | Remittance Advice Remark Code. Extra detail on the adjustment |
| Group code | Who is responsible: CO contractual obligation, PR patient responsibility, OA other adjustment, PI payer-initiated reduction |
| CAS segment | The 835 segment carrying group code, reason code and amount |
| CLP02 | Claim status in the 835. 1 primary, 2 secondary, 4 denied, 22 reversal |
| CO-197 | Precertification, authorization or notification absent |
| CO-45 | Charge exceeds the fee schedule or contracted amount. Usually a routine write-down |
| CO-50 | Not deemed medically necessary by the payer |
| CO-97 / CO-236 | Bundling: the service is included in another or conflicts with a paired code |
| CO-16 | Claim lacks information needed for adjudication |
| CO-18 | Exact duplicate claim or service |
| CO-29 | Time limit for filing has expired |
| NCCI | National Correct Coding Initiative, CMS edits for code pairs and units |
| PTP edit | Procedure-to-procedure edit: a column 1 and column 2 pair that should not be billed together. Modifier indicator 0 never, 1 allowed with supporting documentation, 9 not applicable |
| MUE | Medically Unlikely Edit: maximum units of a code per day |
| NCD / LCD | National and Local Coverage Determinations for Medicare. LCDs apply only in their contractor's jurisdiction |
| MAC | Medicare Administrative Contractor. Novitas covers Jurisdiction H, which includes Texas |
| Timely filing | The payer's limit for submitting a claim after the service date |
| COB | Coordination of benefits: which payer is primary |
| Prior authorization | Payer approval required before a service |
| Reconsideration, appeal | Formal requests to review a denial. Names and levels vary by payer |
| RAG | Retrieval-augmented generation: retrieve evidence, then generate from it |
| BM25 | A keyword ranking function based on term frequency and rarity |
| RRF | Reciprocal rank fusion: combine ranked lists using positions only |
| Constrained decoding | Restricting the model's next-token choices so the output must match a grammar or schema |
| DNS rebinding | An attack where a hostile domain is re-pointed at a local address so a web page can talk to a local service |

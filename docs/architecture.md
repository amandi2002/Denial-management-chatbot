# Architecture

How the Denial Management Chatbot is built and why. Measurements are from the development laptop (Intel i7-10510U, 16 GB RAM, no GPU).

## 1. In one paragraph

An analyst asks a question in plain English. The server pulls out the payer, plan and denial code, looks the codes up in tables, retrieves policy and SOP passages that apply to that payer and plan, and finds the team's most similar past fixes. A local 4B model writes a short answer from that material only, citing each reference, and the server checks the citations before saving the answer to the chat history. The model is the least reliable component, so it never chooses what evidence exists; it only explains it.

## 2. System view

```mermaid
flowchart LR
  U[Browser<br/>Chat + Knowledge pages] -->|/api, SSE| G[HTTP guard<br/>host, origin, rate limit, PHI patterns]
  G --> C[Chat service]
  C --> QP[Query parser<br/>payer aliases, plan, codes, date]
  C --> CT[(Code tables)]
  C --> R[Hybrid retrieval<br/>applicability filter, BM25, exact code, dense, RRF]
  C --> F[Past-fix matcher]
  C --> L[Ollama qwen3.5:4b<br/>streamed text]
  C --> V[Answer validator]
  R --> Q[(Qdrant embedded<br/>bge-m3 vectors)]
  R --> D[(SQLite<br/>documents, chunks, codes, past fixes, chats)]
  F --> D
  I[Knowledge page / CLI import] --> D
  I --> Q
```

| Layer | Technology | Why |
|---|---|---|
| UI | React 19, TypeScript, Vite | Two runtime dependencies; typed API contract |
| API | FastAPI, Pydantic 2, Uvicorn | Typed requests, server-sent events for streaming |
| Generation | Ollama `qwen3.5:4b`, 4,096-token context | No data leaves the machine; no per-token cost |
| Embeddings | Ollama `bge-m3` (1,024 dimensions, measured at runtime) | Strong local retrieval model |
| Vector index | Qdrant embedded | Nothing to install for one user |
| Keyword index | `rank-bm25` | Codes and policy numbers need exact matching |
| Store | SQLite via SQLAlchemy (`create_all` at startup) | Portable; PostgreSQL is a connection-string change |

## 3. Data

| Table | Holds | Notes |
|---|---|---|
| `sources`, `source_documents`, `source_versions`, `chunks` | Indexed policies and SOPs, versioned by content hash, with payer, plan types, states and effective dates | A document whose licence is unconfirmed is stored but never retrieved |
| `code_records` | CARC, RARC and group code descriptions | Each record says whether it is official or an unverified sample |
| `past_fixes` | How earlier denials were resolved: payer, plan, codes, root cause, fix, documents, outcome | Kept apart from policy so a past fix is never presented as payer policy. `data_origin` marks synthetic examples |
| `conversations`, `messages` | Chat history. Each assistant message stores the answer and the references shown with it | `conversations.context` holds the parsed payer/plan/codes for follow-ups |

## 4. Answer pipeline (`services/chat.py: answer_turn`)

| Step | What happens | Guards against |
|---|---|---|
| Parse | `parse_query` reads payer (aliases from `config/payers.yaml`), plan type, state, group code, CARC, RARCs, procedure codes, labelled date of service. Merged onto the chat's previous context | Losing context in follow-ups; "POS 11" read as a plan; "CO" read as Colorado |
| Codes | Exact lookup in `code_records` | Code meanings recalled from model memory |
| Retrieve | `eligible_versions` drops other payers, mismatched plan types or states, and versions not in force on the date; then BM25, exact-code and dense lists are fused with reciprocal rank fusion (k = 60) and relevance floors | Wrong-payer or out-of-date policy cited |
| Conflicts | Two eligible documents for the payer on the same topic produce a notice and both are shown | Silently picking one of two contradictory rules |
| Past fixes | Same CARC required; then payer, RARC, plan, wording and outcome bonuses; top 3 | Fixes for a different denial; other-payer fixes passed off as same-payer |
| Generate | System prompt with 7 rules and fixed headings; the previous exchange (600 chars) for follow-ups; streamed to the browser | Uncited claims; invented deadlines, contacts, URLs |
| Validate | Unknown `[C#/P#/F#]` citations removed; `<think>` blocks removed; day counts, phone numbers and links absent from the reference text flagged | Fabricated citations and numbers |
| Notices | Server-written, e.g. "No Blue Cross Blue Shield of Texas PPO policy is in the knowledge base", unverified code sample, unknown code, conflicts | The model forgetting a caveat |

If Ollama or the model is unavailable, `fallback_answer` lists what was found without a narrative and says so.

## 5. Design decisions

| Decision | Why | Cost |
|---|---|---|
| Filter for applicability before ranking | A wrong-payer passage can never be cited, however similar its text | A document with missing payer or date metadata is not used for payer-specific questions |
| Past fixes as a separate table, not indexed text | Structured matching on CARC and payer is exact; outcome can be weighed; never confused with policy | Free-text-only fix notes match less well |
| Plain markdown answer, not JSON | A 4B model writes better prose than constrained JSON, and streams readably | Less structure to validate; the validator checks citations and numbers, not every sentence |
| Server-written notices | Caveats that matter (missing payer policy, unverified codes) are deterministic | Some repetition with the model's own caveats |
| Short history in the prompt | Follow-ups ("what documents do I need?") make sense; parsed context carries payer and code | A long chat's early detail is not visible to the model |
| No fabricated payer content | The brief forbids inventing policy | Answers for un-indexed payers lean on SOPs and past fixes until real documents are imported |

## 6. Security

Loopback binding; host and origin checks; rate limits; PHI pattern guard on chat messages, added fixes and imported fix files; upload validation; prompt-injection screening at import (suspect chunks are quarantined from model context); reference text framed as data in the prompt. Details in [SECURITY.md](SECURITY.md).

## 7. Known limits

- All indexed documents and past fixes are synthetic.
- The validator checks citations and numbers, not whether each sentence is entailed by its source. In testing the model once relabelled PPO past fixes as HMO; plan mismatches are now spelled out in the prompt.
- Payer recognition depends on the alias list.
- About 2 minutes per answer on CPU.
- Evaluation labels are developer-written.

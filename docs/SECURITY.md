# Security design and threat model

Scope: a single-user, local-first chatbot running on synthetic or de-identified data. This document states what is defended, how, and what is not. It is not a compliance statement. Local inference alone is not HIPAA compliance, and no assessment has been done.

## 1. Assets and trust boundaries

| Asset | Where it lives | Sensitivity |
|---|---|---|
| Chat history, past fixes | `data/local/denials.db` | Moderate once real (de-identified) fixes and questions are entered; synthetic today |
| Policy documents and code tables | `data/raw/`, SQLite, Qdrant | Licence-restricted in some cases |
| Prompts sent to the model | In memory, loopback to Ollama | Contain the analyst's question and past fixes |

Boundaries: the browser to the API; the API to Ollama; the ingestion job to public websites; uploaded files to the parsers; retrieved documents and past fixes to the model prompt.

## 2. Threats and controls

| # | Threat | Control | Where | Tested by |
|---|---|---|---|---|
| 1 | A website open in the analyst's browser sends requests to `127.0.0.1:8000` (DNS rebinding) | `Host` header allowlist; anything else gets 400 | `security/http.py` | `test_host_allowlist_blocks_dns_rebinding` |
| 2 | Cross-site form post to an upload endpoint (multipart needs no CORS preflight) | Unsafe methods refuse a foreign `Origin` and `Sec-Fetch-Site: cross-site` | `security/http.py` | `test_cross_site_writes_are_refused` |
| 3 | API reachable from the network by misconfiguration | Startup refuses a non-loopback `API_HOST` without `API_TOKEN`; token compared in constant time | `config.assert_safe_bind`, `security/http.py` | `test_non_loopback_bind_requires_a_token`, `test_security_headers_and_token` |
| 4 | Questions sent to a remote model | `OLLAMA_BASE_URL` must be loopback unless `ALLOW_EXTERNAL_LLM=true`; no cloud client exists in the code | `config.assert_local_llm` | `test_external_llm_refused_by_default` |
| 5 | A script floods the chat endpoint and queues hours of CPU work | Rate limit per client; one generation slot with a bounded queue; total generation timeout | `security/http.py`, `llm/ollama_client.py` | `test_chat_rate_limit`, `test_second_request_queues_then_gives_up_cleanly`, `test_total_timeout_releases_the_generation_slot` |
| 6 | Oversized or hostile upload | Extension allowlist, size caps, executable magic bytes, PDF header, archive entry count, expansion and ratio limits, unsafe paths, macros; never executed | `security/uploads.py` | `test_upload_rejects_disallowed_and_spoofed`, `test_office_zip_checks` |
| 7 | Prompt injection inside a policy document | Instruction-like chunks quarantined at ingestion; the system prompt declares reference material to be data, not instructions | `security/injection.py`, `services/chat.py` | `test_unlicensed_and_injected_content_never_selected`, `test_injection_detection` |
| 8 | Model invents a citation, deadline, phone number or link | Unknown `[C#/P#/F#]` citations removed; day counts, phone numbers and URLs not present in the reference text flagged under the answer | `services/chat.py: validate_answer` | `test_validator_removes_unknown_citations_and_flags_unsourced_numbers` |
| 9 | Direct identifiers entered while real PHI is disabled | Pattern guard on chat messages, added fixes and imported fix files; the matched value is never echoed | `security/phi_guard.py` | `test_phi_patterns_detected`, `test_chat_rejects_identifiers_and_unknown_conversation`, `test_fixes_list_add_import_delete` |
| 10 | Sensitive data in logs or errors | Access log records path only, never the query string or body; unhandled errors return the exception type and a request ID | `security/http.py`, `main.py` | `test_security_headers_and_token` |
| 11 | Unlicensed content used as evidence | Licence gate on fetch and on retrieval | `ingestion/registry.py`, `retrieval/hybrid.py` | `test_fetch_gate_blocks_unreviewed_sources` |
| 12 | Ingestion job redirected or leaking data | One explicit https URL, allowlisted host, no crawling, cross-host redirect refused, content-type and size checks | `ingestion/fetcher.py` | `test_fetcher_with_mocked_http` |
| 13 | Clickjacking, MIME sniffing, cached responses | `X-Frame-Options: DENY`, `frame-ancestors 'none'`, `nosniff`, `Cache-Control: no-store`, `Referrer-Policy: no-referrer` | `security/http.py` | `test_security_headers_and_token` |
| 14 | Vulnerable dependency or committed secret | `pip-audit`, `npm audit` and a secret scan in CI; `.env` ignored | `.github/workflows/ci.yml` | Workflow not yet executed on GitHub |

## 3. Responsible AI controls

- **Decision support only.** The chatbot never submits anything. Every answer ends with "Review before acting; nothing is sent to the payer."
- **Grounding.** The model sees only code descriptions, applicable passages and past fixes, and must cite them. Past fixes are labelled as examples, not policy, and fixes from another payer or plan are marked as such.
- **Deterministic caveats.** Missing payer policy, unverified code descriptions, unknown codes and conflicting sources are announced by the server, not left to the model.
- **No hidden reasoning stored.** Chain-of-thought is not requested; `<think>` blocks are stripped.

## 4. Not defended

| Gap | Consequence | What production needs |
|---|---|---|
| No per-user identity or roles | Anyone with local access sees every chat | Sign-in and roles |
| No audit trail | Who asked what is not recorded beyond the chat history | Per-user audit log if required by policy |
| No encryption at rest | Disk access exposes the database | Encrypted volume, key management |
| PHI guard is pattern-based | It cannot detect names or free-text clinical detail | An approved de-identification process; this guard stays as a safety net |
| Validator checks citations and numbers only | A sentence can still misstate its source | Analyst review; an entailment check if measured need appears |
| Rate limit and queue are in process memory | Reset on restart | Gateway or shared store |
| Retention not defined | Chats and fixes can be deleted manually; no scheduled retention | Organisation-approved retention rules |

## 5. Before any real patient data

1. Privacy and security assessment by the organisation.
2. Authentication, roles, TLS, encryption at rest, backups.
3. Licence review for every source in `docs/source_inventory.md`.
4. Independent review of the evaluation set by an RCM analyst.
5. A documented retention and deletion procedure.

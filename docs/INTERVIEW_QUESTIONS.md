# Interview question bank: Technical Lead, AI and Application Development

Built from the job flyer: React, Spring Boot, Python, REST APIs, Generative AI and locally hosted LLMs, AI-assisted development tools, Microsoft SQL Server, Azure and AWS, CI/CD and DevSecOps, responsible AI, mentoring, and working with US stakeholders and teams in Colombo and Chennai.

For questions about the demo project itself, use [INTERVIEW_PREP.md](INTERVIEW_PREP.md). For the week's schedule, use [STUDY_PLAN.md](STUDY_PLAN.md).

## How to use this

- Each question has the points a strong answer covers. Learn the points, then say the answer in your own words. Do not memorise sentences.
- Text in `[square brackets]` is yours to fill with something true from your own work. I do not know your history, so I have not written it for you.
- If you have not done something, say so and bridge: "I haven't run that in production. The closest I've done is X, and here is how I'd approach it." A tech lead who is exact about their limits is more convincing than one who bluffs, and follow-up questions expose bluffing quickly.
- "Project link" lines show where the denial copilot gives you a concrete example. Use them. A real example beats a textbook answer.
- Aim for 60 to 90 seconds per answer. Lead with the answer, then the reasoning.

Contents:

1. [Opening and motivation](#1-opening-and-motivation)
2. [Spring Boot and Java](#2-spring-boot-and-java)
3. [REST API design](#3-rest-api-design)
4. [React and front end](#4-react-and-front-end)
5. [Python](#5-python)
6. [SQL Server and databases](#6-sql-server-and-databases)
7. [Architecture and design patterns](#7-architecture-and-design-patterns)
8. [Generative AI and LLMs](#8-generative-ai-and-llms)
9. [Hosting and scaling local models](#9-hosting-and-scaling-local-models)
10. [AI-assisted development tools](#10-ai-assisted-development-tools)
11. [Azure and AWS](#11-azure-and-aws)
12. [CI/CD, DevSecOps and secure coding](#12-cicd-devsecops-and-secure-coding)
13. [Responsible AI and healthcare data](#13-responsible-ai-and-healthcare-data)
14. [Leadership, mentoring and stakeholders](#14-leadership-mentoring-and-stakeholders)
15. [Scenario questions](#15-scenario-questions)
16. [Questions to ask them](#16-questions-to-ask-them)

---

## 1. Opening and motivation

**1.1 Tell me about yourself.**
Structure it in three parts and keep it under two minutes.
- Now: `[current role, years of experience, main stack]`.
- Proof: two achievements with a result, one in application development and one in AI. `[your examples]`
- Next: why this role. You want to lead a team that ships AI features inside real business applications, and you have just built one end to end in the domain they work in.

**1.2 Why a technical lead role, and why now?**
- You already do parts of it: `[design decisions, reviews, unblocking others, talking to stakeholders]`.
- You want responsibility for outcomes, not only for your own tickets.
- State what you will still do hands-on. The flyer says "strong hands-on expertise", so do not describe a pure management role.

**1.3 Why this company and why healthcare?**
- Research them before the interview: what they sell, who their US clients are, what the Colombo office does. Use what you find; do not guess in the room.
- Healthcare revenue cycle is a domain where correctness and auditability matter, which suits how you build.
- Project link: you built a denial-management tool for this interview and learned the domain's vocabulary doing it.

**1.4 This is a night shift on US hours. How will you manage that?**
- Answer plainly and practically: `[your sleep routine, home setup, whether you have worked shifted hours before]`.
- Mention the upside: real-time overlap with US stakeholders shortens feedback loops.
- If you have a constraint, raise it now rather than after an offer.

**1.5 What is your biggest technical strength and your biggest gap?**
- Strength: pick one you can prove with a story. `[example]`
- Gap: pick a real one from the flyer that you are closing, and say what you are doing about it. For example, if Spring Boot or SQL Server is the weaker side for you, say so and describe your plan.

---

## 2. Spring Boot and Java

Your project has no Java, so these answers must stand on their own.

**2.1 How do you structure a Spring Boot REST service?**
- Layers: `@RestController` for HTTP only, `@Service` for business logic and transactions, repository (Spring Data JPA) for persistence.
- DTOs at the API boundary, entities inside. Never expose entities directly; it couples your API to your schema and leaks fields.
- Package by feature for anything beyond a small service, so each feature holds its own controller, service and repository.
- Constructor injection, so dependencies are explicit and classes are testable without the container.

**2.2 What does `@SpringBootApplication` do, and what is auto-configuration?**
- It combines `@Configuration`, `@EnableAutoConfiguration` and `@ComponentScan`.
- Auto-configuration creates beans conditionally, based on what is on the classpath and which properties are set. A starter dependency brings the libraries plus the auto-configuration for them.
- Your own bean of the same type normally replaces the default, because the defaults are declared "if missing".

**2.3 How do you handle validation and errors?**
- Bean Validation annotations on request DTOs (`@NotNull`, `@Size`, `@Valid` on the parameter).
- One `@RestControllerAdvice` with `@ExceptionHandler` methods, so every error has the same shape. Problem Details (RFC 7807) is a good standard shape.
- Map domain exceptions to status codes there: 400 validation, 404 not found, 409 conflict, 422 business rule.
- Never return stack traces or echo sensitive input. Log with a correlation ID and return that ID.
- Project link: the copilot's error handler returns the location and message but not the submitted value, and includes a request ID.

**2.4 Explain `@Transactional`. What are the common mistakes?**
- Put it on service methods. It opens a transaction, commits on success, rolls back on failure.
- It works through a proxy, so a method calling another method in the same class bypasses it.
- By default it rolls back on unchecked exceptions only. Use `rollbackFor` if a checked exception should roll back.
- Use `readOnly = true` for queries. Keep transactions short and never hold one open across a remote call.
- Know propagation (`REQUIRED` is the default; `REQUIRES_NEW` starts a separate one) and that isolation can be set per transaction.

**2.5 What is the N+1 query problem in JPA and how do you fix it?**
- Loading a list, then lazily loading a relation for each row: one query plus N more.
- Fixes: a fetch join, `@EntityGraph`, batch fetching, or a DTO projection that selects only what the screen needs.
- Find it by logging SQL in tests or watching query counts. Turn off open-session-in-view so lazy loading in the web layer fails loudly instead of hiding the problem.

**2.6 How do you secure a Spring Boot API?**
- Spring Security is a chain of filters configured through a `SecurityFilterChain` bean.
- For a stateless API: OAuth 2.0 / OpenID Connect, with the service as a resource server validating JWTs from the identity provider (Entra ID, Cognito, Okta).
- Authorise at two levels: URL rules and method security (`@PreAuthorize`). Always check ownership of the record on the server, not only the role.
- CSRF protection matters for cookie sessions; for bearer-token APIs it is normally disabled. Configure CORS to the known front-end origins.
- Secrets come from a vault, not from `application.yml` in the repository.

**2.7 How do you manage configuration across environments?**
- `application.yml` with profiles, values overridden by environment variables, typed access through `@ConfigurationProperties`.
- Secrets from Key Vault or Secrets Manager at runtime.
- The same build artefact is promoted through every environment; only configuration changes.

**2.8 How do you test a Spring Boot service?**
- Unit tests for services with mocks: fast and most numerous.
- Slice tests: `@WebMvcTest` for controllers with MockMvc, `@DataJpaTest` for repositories.
- A few `@SpringBootTest` integration tests, with Testcontainers for a real database rather than an in-memory substitute that behaves differently.
- Contract tests where another team consumes your API.

**2.9 How do you manage database schema changes?**
- Versioned migrations with Flyway or Liquibase, run as part of deployment, never by hand.
- Backward-compatible steps ("expand then contract"): add the new column, deploy code that writes both, migrate data, then remove the old one. That allows rolling deployments and rollback.
- Project link: the copilot uses Alembic the same way; migrations are applied at startup.

**2.10 How do you make a service production-ready?**
- Actuator for health, readiness and liveness; Micrometer metrics; structured logs with a correlation ID.
- Timeouts on every outbound call; retries only for idempotent operations; a circuit breaker (Resilience4j) for a failing dependency.
- Connection pool sized against the database's limits. Pagination on every list endpoint. Graceful shutdown.

**2.11 A Spring Boot service needs to call a Python AI service that takes 60 seconds. How do you design that?**
- Do not hold an HTTP thread for 60 seconds at scale. Submit a job, return 202 with a job ID, and let the client poll or receive a server-sent event or webhook.
- Put a queue between them (Service Bus, SQS) so load spikes buffer and workers scale separately.
- Idempotency key on submission so a retry does not run the model twice. Timeouts and a dead-letter queue.
- For low volume, a synchronous call with a generous timeout and a streaming response is acceptable.
- Project link: the copilot streams progress events and runs one generation at a time behind a queue for exactly this reason.

**2.12 Which recent Java features do you use?**
- Records for DTOs, `var`, switch expressions and pattern matching, text blocks, streams and `Optional` used with restraint.
- Virtual threads (Java 21) make blocking I/O code scale without a reactive rewrite.
- Only claim the ones you have used. `[your example]`

---

## 3. REST API design

**3.1 What makes a REST API well designed?**
- Resources as nouns, HTTP methods as verbs, correct status codes, consistent error body.
- Pagination, filtering and sorting on collections. Idempotent `PUT` and `DELETE`; idempotency keys for `POST` where a retry would be harmful.
- Versioning from day one. An OpenAPI contract that front-end and back-end both build against.

**3.2 How do you version an API?**
- URL path (`/v1/`) is the simplest and most visible; header versioning is cleaner but harder to test and cache.
- Prefer additive, backward-compatible change so versions are rare. Deprecate with notice and usage metrics before removing.

**3.3 PUT versus PATCH versus POST?**
- `POST` creates or triggers an action and is not idempotent. `PUT` replaces the whole resource and is idempotent. `PATCH` changes part of it.

**3.4 How do you handle authentication and authorisation for an API used by a React app?**
- OpenID Connect authorisation code flow with PKCE. Short-lived access tokens, refresh handled safely.
- Prefer httpOnly, secure, same-site cookies or a backend-for-frontend over tokens in `localStorage`, which any injected script can read.
- Authorisation is enforced on the server for every request. The UI hiding a button is not security.

**3.5 How do you handle long-running operations and real-time updates?**
- 202 Accepted with a status resource; or server-sent events for one-way progress; or WebSockets for two-way.
- Project link: the copilot uses server-sent events to stream pipeline stages and a token counter.

**3.6 How do you protect an API from abuse?**
- Authentication, rate limiting, payload size limits, input validation, timeouts, and a gateway or WAF in front.
- Project link: the copilot has all of these in one middleware, including a host allowlist against DNS rebinding.

---

## 4. React and front end

**4.1 A screen with a large filterable table is slow. What do you do?**
- Measure first: React DevTools Profiler to see what re-renders and why; the browser Performance tab for long tasks.
- Usual causes: every row re-rendering on each keystroke, unstable props or keys, heavy work during render, too many DOM nodes.
- Fixes in order: virtualise the list; debounce the filter input; memoise rows (`React.memo`) and expensive calculations (`useMemo`); keep stable callbacks (`useCallback`) where a memoised child depends on them; move state down so less of the tree re-renders; paginate or filter on the server.

**4.2 When does a component re-render?**
- When its state changes, its parent re-renders, or a context it reads changes.
- Re-rendering is not the same as updating the DOM; React compares the result and only patches differences. Optimise only what the profiler shows is slow.

**4.3 Explain `useEffect` and its common mistakes.**
- It synchronises a component with something outside React: a subscription, a timer, a request.
- Mistakes: missing dependencies causing stale values; no cleanup causing leaks; using an effect to compute something that could be calculated during render; fetching without handling races or cancellation.
- For server data, a query library (TanStack Query) handles caching, retries and stale data better than hand-written effects.

**4.4 How do you choose state management?**
- Local state first. Lift it only when two components need it.
- Context for values that rarely change (theme, user). It re-renders every consumer, so it is poor for fast-changing data.
- A store (Redux Toolkit, Zustand) for complex shared client state. A query library for server state.
- Project link: the copilot uses only local state and a small hash router, because six pages did not justify a store. Be ready to say what you would add as it grows.

**4.5 Why do keys matter in lists?**
- React uses the key to match items between renders. An index as key breaks when items are inserted, removed or reordered: state attaches to the wrong row.

**4.6 Controlled versus uncontrolled inputs?**
- Controlled: React state is the source of truth. Uncontrolled: the DOM holds the value and you read it through a ref. A form library (React Hook Form) keeps large forms fast with validation.

**4.7 How do you make a React app secure?**
- React escapes output by default; avoid `dangerouslySetInnerHTML`, and sanitise if you must use it.
- Do not keep long-lived tokens in `localStorage`. Use a Content Security Policy. Keep dependencies patched and audited.
- Never trust the client: all validation and authorisation is repeated on the server.

**4.8 How do you test a front end?**
- Component tests with React Testing Library, testing behaviour the user sees, not implementation details.
- A small number of end-to-end tests (Playwright, Cypress) for the critical paths. Type checking with TypeScript catches a class of bugs for free.
- Be honest about the project: it has type checking and a production build in CI, and no automated UI tests yet. Say that is the next thing you would add.

**4.9 Why TypeScript?**
- Compile-time checking of the contract between components and with the API; safer refactoring; better tooling.
- Project link: `types.ts` mirrors the server's Pydantic response contract.

**4.10 What changes with React Native?**
- Same component and state model; it renders native views instead of the DOM, so no HTML or CSS, and styling is a subset of flexbox.
- You deal with navigation libraries, platform-specific code, app-store release cycles, device permissions and offline behaviour.
- Share business logic and API clients with the web app; do not expect to share UI. Only claim what you have shipped. `[your experience, or say it is new to you]`

---

## 5. Python

**5.1 Why Python for the AI services and not put everything in Spring Boot?**
- The model, embedding and data libraries are Python-first. Keep each language where it is strongest: Java for the transactional business system, Python for the AI service, with a clear REST contract between them.

**5.2 How do you structure a production FastAPI service?**
- Routers, services, repositories; Pydantic models for input and output; dependency injection for sessions and clients; settings from environment variables; migrations; tests with fakes for external services.
- Project link: this is the copilot's exact structure.

**5.3 Async versus threads versus processes in Python?**
- `asyncio` for many concurrent I/O waits. Threads for blocking I/O libraries. Processes for CPU-bound work, because of the global interpreter lock.
- In a web service, never run blocking or CPU-heavy work on the event loop; push it to a worker pool or a job queue.

**5.4 How do you manage dependencies and reproducibility?**
- A virtual environment, pinned versions, a lock file, and a vulnerability audit in CI.
- Project link: pinned `requirements.txt`, `pip-audit` clean.

**5.5 How do you test code that calls an LLM?**
- Put the model behind an interface and inject a scripted fake in tests, so the suite is fast, deterministic and offline.
- Test the deterministic parts exactly (parsing, validation, rules). Evaluate the model separately against a labelled set.
- Project link: 114 offline tests with a fake model; a separate 33-case evaluation with the real one.

---

## 6. SQL Server and databases

**6.1 A query that took 200 ms now takes 30 seconds and the code did not change. How do you investigate?**
- Confirm scope: one query or everything; since when; what else changed (data volume, deployment, index maintenance, statistics).
- Look at the actual execution plan and compare with the earlier one. Query Store keeps plan history and shows regressed queries; you can force the previous good plan as a quick mitigation.
- Usual causes: parameter sniffing (a plan cached for an unrepresentative parameter), stale statistics, a missing or fragmented index, data growth turning a seek into a scan, blocking by another session, an implicit type conversion that prevents index use.
- Fixes: update statistics; add or adjust an index (a covering index with `INCLUDE` removes key lookups); rewrite the predicate so it can use an index; for sniffing, `OPTION (RECOMPILE)` or `OPTIMIZE FOR` on that query.
- Check blocking with the dynamic management views before blaming the plan.

**6.2 Clustered versus non-clustered index?**
- The clustered index is the table itself, stored in key order; there is one per table. A non-clustered index is a separate structure pointing back to the row.
- Choose a clustered key that is narrow, unique and ever-increasing. Add non-clustered indexes for the queries you actually run, and remember each one slows writes.
- Know covering indexes, filtered indexes, and that columnstore suits analytics.

**6.3 Explain isolation levels and when you would change the default.**
- Read uncommitted, read committed (the default), repeatable read, serializable, and snapshot.
- Higher isolation prevents more anomalies and causes more blocking. Read committed snapshot isolation lets readers see the last committed version without blocking writers, which fixes many reader-writer blocking problems.
- Avoid `NOLOCK` as a habit: it can return rows that were never committed.

**6.4 What causes deadlocks and how do you resolve them?**
- Two sessions each hold a lock the other needs. SQL Server picks a victim and returns error 1205.
- Capture the deadlock graph (Extended Events) to see the statements and resources.
- Prevent: access tables in the same order everywhere; keep transactions short; add the index that stops a scan from locking too much; consider snapshot isolation. Retry the victim in the application.

**6.5 How do you protect sensitive data in SQL Server?**
- Least privilege, no shared admin logins, separate roles for applications and people.
- Transparent Data Encryption for data at rest; TLS in transit; Always Encrypted for specific columns so even administrators cannot read them.
- Row-level security and dynamic data masking where they fit. Auditing of access. Parameterised queries everywhere to prevent injection.

**6.6 Backup and recovery: what do you set up?**
- Start from the recovery point and recovery time the business needs.
- Full, differential and transaction log backups; full recovery model for point-in-time restore. Test restores regularly: a backup you have never restored is a hope.
- High availability with availability groups; on Azure SQL much of this is managed.

**6.7 Stored procedures or an ORM?**
- An ORM for ordinary create, read, update and delete: faster to build and easier to test. Hand-written SQL or procedures for heavy reporting, bulk operations and hot paths.
- Whichever you use, look at the SQL it produces and keep business rules in one layer, not split between code and procedures.

**6.8 How do you paginate large results?**
- `OFFSET ... FETCH` is simple but slows on deep pages because the skipped rows are still read. Keyset pagination ("where id greater than the last one seen") stays fast and stable.

**6.9 SQL Server versus PostgreSQL: what differs when you support both?**
- Dialect (T-SQL versus PL/pgSQL), identity versus sequences, `TOP` versus `LIMIT`, date and string functions, default case sensitivity, and concurrency model (PostgreSQL is multi-version by default).
- Keep SQL portable behind the ORM, run the test suite against both, and keep migrations per engine where they diverge.
- Project link: the copilot's models are portable and its deployment notes list what to check. It has only been run on SQLite, so say that plainly.

---

## 7. Architecture and design patterns

**7.1 How do you decide between a monolith and microservices?**
- Start with a well-structured monolith. Split a service out when there is a real reason: independent scaling, a different technology (a Python AI service), a separate team, or a different release cadence.
- Microservices trade code complexity for operational complexity: networking, tracing, data consistency, deployment. A small team pays that cost heavily.

**7.2 Which design patterns do you use most?**
- Layered architecture; ports and adapters to isolate external systems; repository; strategy for interchangeable algorithms; factory; observer or publish-subscribe for events; circuit breaker and retry for resilience.
- Give one real use each rather than definitions. Project link: the AI runtime sits behind three interfaces, so tests swap in fakes and a different model server needs one adapter.

**7.3 What are your coding standards and how do you enforce them?**
- Agree a short written standard; automate everything a tool can check (formatter, linter, static analysis) so reviews are about design.
- Definition of done: tests, review, documentation of decisions, security checks passing.
- Enforce in CI, not by memory. Project link: lint, static security analysis and dependency audits gate the build.

**7.4 How do you document architecture decisions?**
- A short decision record per significant choice: context, decision, alternatives, consequences, and when to revisit.
- Project link: the decision table in `architecture.md` has exactly those columns.

**7.5 How do you design for scalability?**
- Stateless services behind a load balancer; state in the database, cache or queue. Asynchronous work through queues. Caching with a clear invalidation rule. Database: indexes, read replicas, partitioning only when measured.
- Find the bottleneck by measuring before changing anything.

**7.6 How do you handle technical debt?**
- Make it visible in the backlog with its cost. Fix it when you are already working in that code. Reserve steady capacity rather than asking for a "refactoring sprint".
- Explain it to stakeholders in terms of delivery speed and risk, not code quality.

**7.7 How do you approach modernising a legacy application?**
- Understand it and put tests around current behaviour first. Replace it piece by piece behind a routing layer (the strangler pattern) rather than a rewrite. Migrate data in steps with reconciliation. Keep a rollback at each step.

**7.8 What does a good design review look like?**
- A short written proposal read in advance: problem, options, recommendation, risks. The review tests the reasoning and the failure cases. The decision and its owner are recorded.

---

## 8. Generative AI and LLMs

**8.1 Explain RAG and when you would use it instead of fine-tuning.**
- Retrieval-augmented generation: find the relevant passages, put them in the prompt, and have the model answer from them.
- Use RAG when knowledge changes, must be cited, or is private. Use fine-tuning to change behaviour or style, or to teach a narrow task. They can be combined, and RAG comes first.
- Project link: payer policy changes quarterly, so retrieval, not weights.

**8.2 How do you reduce hallucination?**
- Do not ask the model for facts you can compute or look up. Ground it in retrieved evidence. Constrain the output format. Validate the output against the evidence. Let it say "not enough information". Keep a person in the loop for consequential output. Measure with an evaluation set.
- Project link: citation enum, verbatim-quote check, deterministic deadline, abstention status.

**8.3 What is an embedding, and how does vector search work?**
- A vector that places text so that similar meanings are close together. Search embeds the query and finds the nearest stored vectors, usually with an approximate index for speed.
- It is weak on exact identifiers and rare terms, which is why you combine it with keyword search (hybrid) and often a reranker.

**8.4 How do you chunk documents?**
- By structure first (headings, sections, tables kept whole), then by size with overlap. Keep the source, page and section with every chunk.
- Too small loses context; too large dilutes the match and wastes the context window. Tune it on your own questions.

**8.5 How do you evaluate an LLM application?**
- A labelled set of realistic cases, including ones where the right answer is "I don't know".
- Separate metrics for retrieval (was the right passage found) and generation (is the answer supported, correct, well-formed), plus latency and cost.
- Scored by code or by people, not only by the same model. Run it on every prompt, model or retrieval change, and compare before and after.
- Project link: 33 labelled cases; the report shows status mix, validator interventions and latency for the real model.

**8.6 What is prompt injection and how do you defend against it?**
- Text in the input or in a retrieved document that tries to override the instructions.
- No single filter is enough. Treat all retrieved text as data; limit what the model can do (least privilege for tools and data); validate output; require approval for consequential actions; screen and quarantine suspicious content.
- Project link: quarantine at ingestion, untrusted-evidence framing, and structural limits on what the model can cite or recommend.

**8.7 How do you get reliable structured output?**
- Ask for JSON against a schema and use constrained decoding where the runtime supports it. Validate with a schema library. Retry once with the error, then fall back safely.
- Field order matters with small models, because they generate in order.

**8.8 What do temperature, context window and tokens mean in practice?**
- Tokens are the units the model reads and writes; cost and latency scale with them. The context window is the limit on prompt plus output. Temperature controls randomness: low for extraction and factual work, higher for creative work.

**8.9 What are agents and tool calling, and when are they appropriate?**
- The model chooses to call functions you expose and uses the results, possibly over several steps.
- Useful when the path is not known in advance. They add latency, cost and failure modes, and need strict permissions, limits on steps, and logging.
- For a predictable workflow, a fixed pipeline is cheaper and easier to test. Project link: one retrieval and one generation per question, by design.

**8.10 How do you choose a model?**
- Start from the task and constraints: quality needed, latency, cost, data residency, licence. Shortlist, then decide on your own evaluation set, not public leaderboards.
- Prefer the smallest model that passes. Keep the application independent of the model so you can swap it.

**8.11 How do you monitor an LLM feature in production?**
- Latency and time to first token, tokens in and out, error and fallback rates, cost per request.
- Quality signals: validation failures, user edits and rejections, flagged answers. Sample outputs for review.
- Log without sensitive content. Version prompts and models so a change in behaviour can be traced.
- Project link: the Settings page shows status mix, latency percentiles, validator interventions and analyst decisions from stored answers.

**8.12 Build versus buy: a hosted model API or your own?**
- Hosted: best quality, no operations, pay per token; needs the right contract and data terms. Self-hosted: data stays in your network and cost is fixed; you own capacity, upgrades and quality.
- For patient data, both can be acceptable: a HIPAA-eligible cloud service under a business associate agreement, or a private deployment. The decision belongs to compliance as much as engineering.

---

## 9. Hosting and scaling local models

The flyer names "deploying and scaling locally hosted LLMs" specifically.

**9.1 How would you serve a local model for 50 internal users?**
- Estimate load first: requests per minute at peak, tokens in and out, acceptable latency.
- Use a GPU server with a serving engine built for concurrency (vLLM or Text Generation Inference), which batches requests continuously. Ollama and llama.cpp are excellent for development and single users, and weaker for many concurrent users.
- Put a gateway in front: authentication, rate limits, a queue, timeouts, logging without content.
- Two nodes for availability. Monitor tokens per second, queue time and GPU memory.
- Project link: the copilot is the single-user version. Its measured CPU speed of about six tokens per second is the reason a GPU is the first production change.

**9.2 How do you size the hardware?**
- GPU memory must hold the model weights plus working memory for each concurrent request's context. Quantisation shrinks the weights: a 4-bit model needs roughly a quarter to a third of the full-precision memory, with a small quality cost.
- Throughput depends on the model size, the GPU and batching. Measure with your real prompt sizes; do not trust a single headline number.

**9.3 What is quantisation?**
- Storing weights with fewer bits (for example 4-bit instead of 16-bit). Smaller and faster, slightly less accurate. Check the effect on your own evaluation set before adopting it.

**9.4 How do you make it faster and cheaper?**
- Shorter prompts and bounded outputs; caching of identical requests and of shared prompt prefixes; a smaller model for easy tasks and a larger one only when needed; batching; streaming so the user sees progress.
- Project link: output budget in the schema, draft cache, keep-alive, single generation queue.

**9.5 How do you roll out a new model version safely?**
- Run the evaluation set against it. Shadow or canary it on a small share of traffic. Keep the previous version ready for rollback. Version prompts with the model, because a prompt tuned for one model can regress on another.

**9.6 What goes wrong with locally hosted models in production?**
- Out-of-memory under concurrent load; long cold starts; latency spikes without queueing; silent quality regressions after an upgrade; no capacity plan for growth; no one owning patching of the serving stack.

---

## 10. AI-assisted development tools

**10.1 How do you use Claude, ChatGPT and Copilot in your own work?**
- Be specific about tasks: scaffolding, tests, refactoring, explaining unfamiliar code, debugging hypotheses, documentation. `[your real examples]`
- Describe your verification: you read every change, run tests, and check anything security-sensitive yourself.
- Project link: the copilot was built from a written specification (`CLAUDE.md`) with tests and an evaluation as the acceptance check. That is a strong, concrete example.

**10.2 What rules would you set for a team?**
- Approved tools and accounts only, on plans whose terms keep your code out of training.
- Never paste patient data, secrets, credentials or client-confidential material into a prompt.
- The author owns the code. AI output gets the same review, tests and security scans as any other code.
- Write the task down first: context, constraints, acceptance criteria. Keep shared instruction files in the repository so everyone gets consistent results.
- Check licences on larger generated blocks.

**10.3 What are the risks?**
- Plausible but wrong code; invented APIs; insecure patterns; outdated library usage; subtle logic errors that pass a quick read.
- Juniors learning less if they accept output without understanding it. Larger pull requests that are harder to review.
- Data leakage through prompts.

**10.4 How do you measure whether the tools help?**
- Lead time for changes, review turnaround, defect and rollback rates, test coverage on new code, and developer feedback. Compare over time; do not use lines of code.

**10.5 How do you keep juniors learning?**
- Ask them to explain the generated code in review. Have them write the tests themselves. Pair on prompts and on reading the output critically. Rotate tasks that must be done without the assistant.

---

## 11. Azure and AWS

Only claim services you have used. For the rest, show you know what they are for.

**11.1 How would you deploy a React, Spring Boot and Python application on Azure?**
- Front end as a static site behind a CDN or Front Door. APIs as containers on App Service, Container Apps or AKS. Azure SQL for the database. Blob Storage for files. Key Vault for secrets. Entra ID for sign-in. Application Insights for monitoring. Private endpoints so the database is not on the public internet.

**11.2 And on AWS?**
- S3 and CloudFront for the front end. ECS on Fargate or EKS for containers. RDS for the database. S3 for files. Secrets Manager. Cognito or IAM Identity Center. CloudWatch. Private subnets and security groups.

**11.3 App Service versus containers versus Kubernetes versus serverless?**
- A managed app platform is the least work for a standard web app. Managed containers add portability. Kubernetes gives the most control and the most operational load; choose it when you need it. Functions suit short, event-driven work and are a poor fit for long model calls.

**11.4 How do you manage infrastructure?**
- As code (Terraform, Bicep or CloudFormation), reviewed and versioned like application code, with separate environments built from the same definitions.

**11.5 How do you control cost?**
- Tag resources, set budgets and alerts, right-size, shut down non-production out of hours, use reserved capacity for steady load, and review the bill monthly. GPUs dominate the cost of AI workloads, so measure utilisation.

**11.6 What is the shared responsibility model?**
- The provider secures the platform; you secure what you build and configure on it: identity, network rules, data, patching of what you manage. Most cloud breaches are configuration mistakes on the customer side.

**11.7 What do you need to host health data in the cloud?**
- A business associate agreement with the provider and use of services that are in scope for it. Encryption in transit and at rest, access control and audit logging, network isolation, backup and retention policies. Compliance is the organisation's whole process, not a setting.

**11.8 Deployment strategies?**
- Rolling, blue-green (two environments, switch traffic) and canary (a small share first). Feature flags separate deploying code from releasing a feature. Always have a tested rollback.

---

## 12. CI/CD, DevSecOps and secure coding

**12.1 Describe your pipeline from commit to production.**
- On every pull request: build, unit tests, lint, static security analysis, dependency vulnerability scan, secret scan.
- On merge: build one immutable artefact or image, scan it, deploy to a test environment, run integration and smoke tests.
- Promote the same artefact to staging and production with an approval where required. Database migrations run as a step. Health checks gate the rollout; rollback is automated.
- Project link: the copilot's CI workflow has the pull-request stages. It has not run on a hosted runner and there is no deployment stage yet; say so.

**12.2 What does DevSecOps mean to you?**
- Security checks built into the pipeline and the design, owned by the team, not a gate at the end. Threat modelling for new features, automated scanning, least privilege, secrets management, and patching as routine work.

**12.3 What is your branching strategy?**
- Short-lived branches off a protected main, small pull requests, required review and passing checks, and feature flags for unfinished work. Long-lived branches cause painful merges.

**12.4 Name the main web application risks and how you prevent them.**
- Broken access control: check permission and ownership on the server for every request.
- Injection: parameterised queries, never string-built SQL.
- Cross-site scripting: output encoding, a Content Security Policy.
- Cross-site request forgery: same-site cookies or tokens, origin checks.
- Weak authentication and session handling: a standard identity provider, multi-factor authentication.
- Vulnerable dependencies: pinned versions and automated audits.
- Sensitive data exposure: encryption, minimal logging, no secrets in code.
- Server-side request forgery: allowlists for outbound requests.
- Project link: `SECURITY.md` lists twenty threats with the control and the test for each.

**12.5 How do you manage secrets?**
- In a vault, injected at runtime, rotated, and never in the repository or in images. A secret scan in CI, and immediate rotation if one leaks.

**12.6 How do you handle a production incident?**
- Stabilise first: roll back or mitigate. One person coordinates; communicate early and regularly to stakeholders. Afterwards, a blameless review: timeline, root cause, what made it hard to detect, and actions with owners.

**12.7 How do you make releases low-risk?**
- Small, frequent releases; automated tests; backward-compatible database changes; feature flags; canary rollout; monitoring with alerts tied to user impact; a rehearsed rollback.

**12.8 What do you look for in a security code review?**
- Authorisation on every endpoint; input validation at trust boundaries; no secrets or personal data in logs; safe file handling; error messages that do not leak internals; dependency changes.

---

## 13. Responsible AI and healthcare data

**13.1 What does responsible AI mean in a healthcare product?**
- People stay accountable: the system supports a decision and a qualified person makes it.
- It is transparent about its sources and its uncertainty, and it can decline to answer.
- Privacy is designed in. Outputs are tested, monitored and auditable. Its limits are stated to users.
- Project link: mandatory review, abstention, evidence shown, exclusions explained, audit trail.

**13.2 What do you know about HIPAA as an engineer?**
- It protects identifiable health information. The Privacy Rule governs use and disclosure, including the "minimum necessary" principle. The Security Rule requires administrative, physical and technical safeguards for electronic records. Vendors handling such data sign a business associate agreement.
- For engineers that means access control, audit logs, encryption, minimal data in logs and prompts, and breach procedures.
- Say clearly that you are not a compliance officer and would work with theirs.

**13.3 What is de-identification?**
- Two recognised methods: removing a defined list of eighteen identifier types (Safe Harbor), or a qualified expert determining the re-identification risk is very small. Removing names alone is not de-identification.

**13.4 Can patient data be sent to a model?**
- Only through an approved path: a private deployment, or a cloud service covered by a business associate agreement and configured not to retain or train on the data. Send the minimum needed. Decide it with compliance, document it, and log access.

**13.5 How do you handle bias and errors in AI output?**
- Test on cases that represent the real population and the hard edges. Monitor outcomes by segment where that is possible. Give users a way to flag errors and feed those back into evaluation. Keep the human decision for anything consequential.

---

## 14. Leadership, mentoring and stakeholders

Use the STAR shape for each: situation, task, action, result. Prepare six true stories in advance and reuse them across questions.

**14.1 How do you run code reviews?**
- Purpose: correctness, design, shared knowledge. Tools catch style.
- Small pull requests, reviewed within a day. Comment on the code, not the person; explain why; label what is blocking and what is a suggestion. Approve when it is better than before, not when it is perfect.

**14.2 How do you mentor developers?**
- Find out what each person wants to grow in. Give stretch work with support. Pair on hard problems. Give specific, timely feedback. Let them present their own work. `[an example of someone you helped grow]`

**14.3 Tell me about a conflict in your team.**
- `[your story]`. Show that you listened to both sides, went back to the shared goal and the evidence, decided, and kept the relationship intact.

**14.4 Tell me about a project that went badly.**
- `[your story]`. Own your part, say what you changed afterwards, and avoid blaming others.

**14.5 How do you translate business requirements into technical work?**
- Ask what outcome they need and how they will know it worked. Write it back in plain language with acceptance criteria and examples. Slice it into deliverable pieces, flag risks and assumptions early, and demo often.

**14.6 How do you work with stakeholders in another time zone?**
- A fixed overlap window for decisions; written updates that stand on their own; decisions and action owners recorded; demos instead of status reports; bad news early.

**14.7 How do you coordinate two teams in Colombo and Chennai?**
- Clear ownership per component, a shared definition of done, one backlog and one release calendar, shared standards enforced in CI, and regular joint reviews so they solve problems together and not through you.

**14.8 How do you balance new development with business-as-usual support?**
- Make support load visible and measured. Protect development time with a rotation for support. Fix the root causes of recurring tickets. Agree priorities with the business rather than deciding silently.

**14.9 How do you estimate?**
- Break work down, estimate with the team, give ranges with assumptions, and include testing, review and release. Re-estimate when you learn more, and say so early.

**14.10 How do you keep your own skills current, and your team's?**
- `[what you actually do]`. For the team: time for learning, internal demos, trying new tools on low-risk work, and writing down what was learned.

---

## 15. Scenario questions

**15.1 A US stakeholder wants a feature in two weeks. Your teams say six.**
- Do not answer yes or no. Find out what is fixed: the date, the scope or the outcome. Ask what happens on that date.
- Offer options: a smaller first version in two weeks with the rest phased; or the full scope with more people and the risk that carries; or the full scope in six.
- State the risks of each plainly and let them choose. Confirm in writing, then protect the team from scope creep.

**15.2 Production is down at 2 a.m. your time and the US client is waiting.**
- Acknowledge to the client within minutes with what you know and when you will update. Mitigate first, usually by rollback. Bring in only the people needed. Update on a fixed interval. Review afterwards.

**15.3 A senior developer keeps merging code without tests.**
- Talk privately and find out why. Agree the standard and make CI enforce it so it is not personal. Help them catch up. Escalate only if it continues.

**15.4 You are asked to add an AI feature to an existing application with patient data.**
- Clarify the user problem and how success is measured. Check the data path with compliance first. Prototype on synthetic or de-identified data. Build an evaluation set before tuning. Keep a person in the loop. Roll out to a small group and measure.
- Project link: this is the approach the copilot follows.

**15.5 The model's answers are wrong 10% of the time and users are losing trust.**
- Collect the failures and classify them: retrieval missed, model misread, bad source data, or unclear question. Fix the largest class first. Add those cases to the evaluation set. Show sources and confidence so users can check. Do not hide the error rate.

**15.6 Your team says the AI coding assistant is producing bugs.**
- Look at the actual defects. Usually the cause is unreviewed large changes or vague prompts. Reinforce review and tests, shrink pull requests, share good task-writing practice, and measure defect rates before and after.

**15.7 You inherit an application with no tests and frequent incidents.**
- Stabilise: monitoring, alerts, a rollback path. Add tests around the areas that break most. Fix root causes of the top incidents. Introduce CI gates gradually. Report progress with incident and lead-time numbers.

---

## 16. Questions to ask them

Pick four or five.

- What does the first 90 days look like for this role, and what would make you say the hire was a success?
- Which AI features are in production today, and which are planned?
- How is the work split between the Colombo and Chennai teams and the US side?
- Are your models hosted in-house, in the cloud, or both, and who decides what data may be sent to them?
- What does the current pipeline look like from commit to production?
- How large is the team I would lead, and what is the balance of hands-on work to leadership?
- What are the exact working hours, and how much overlap with the US team is expected?
- What is the biggest technical problem the team is facing right now?

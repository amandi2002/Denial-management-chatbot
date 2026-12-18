# Seven-day study plan

For the Technical Lead (AI and Application Development) interview. It assumes about four hours a day. If you have less, follow the "if short on time" line for each day.

I cannot promise an outcome. What a week can do is make sure every area on the flyer has a clear, true answer behind it, and that your demo runs without surprises.

Material:

- [INTERVIEW_QUESTIONS.md](INTERVIEW_QUESTIONS.md): the question bank, by flyer area.
- [INTERVIEW_PREP.md](INTERVIEW_PREP.md): the demo project, its decisions and its weaknesses.
- [architecture.md](architecture.md), [SECURITY.md](SECURITY.md), [DEPLOYMENT.md](DEPLOYMENT.md): depth behind the project answers.

## Where to spend the time

The project already proves React, Python, REST, local LLMs, security thinking and CI. It proves nothing about three items on the flyer. Those are where an interviewer will probe, so they get the most hours.

| Area | Evidence you have | Risk | Share of the week |
|---|---|---|---|
| Spring Boot and Java | None in the project | High | 20% |
| SQL Server | None in the project (it uses SQLite) | High | 15% |
| Azure and AWS, CI/CD | A written design and a CI file; nothing deployed | Medium | 15% |
| LLMs, local hosting and scaling | Strong, with measurements, but single-user and CPU only | Medium | 15% |
| React and REST | Working front end; no UI tests, no state library | Low to medium | 10% |
| Leadership stories | Yours to prepare; nothing here can supply them | High if unprepared | 15% |
| Demo and project questions | Ready | Low, if rehearsed | 10% |

## How to study

- **Say answers out loud.** Reading feels like knowing. Speaking shows whether you do. Record yourself on day 4 and day 7.
- **Close the notes first.** Try the answer, then check it. Mark each question green, amber or red, and spend the next session on red.
- **Build something small in the weak areas.** One hour of writing a Spring Boot endpoint teaches more than three hours of reading about it.
- **Every day starts with 20 minutes on yesterday's red questions.**
- **Never claim what you have not done.** Prepare the bridge sentence instead: "I haven't run that in production; the closest I've done is X; here is how I'd approach it."

## Day 1: your story and the demo

Goal: you can present yourself and the project without notes.

1. Write and rehearse "tell me about yourself" (section 1 of the question bank). Two minutes, timed.
2. Run the demo end to end twice using the runbook in `INTERVIEW_PREP.md` section 4. Start with `start.cmd`. Ask one question in advance so an answer is on screen.
3. Learn the table in `INTERVIEW_PREP.md` section 6, "what I found wrong, what I changed, and the evidence". Pick three rows you can tell as stories: the deadline citation, the missing citations, and the local API guard.
4. Read section 7, the mapping to the role, so you know exactly what the project does and does not show.
5. Research the company: what they sell, who their clients are, what the Colombo office does. Write five lines.

Check: can you give the 30-second and two-minute pitch, and explain why the model is "the least trusted component"?

If short on time: do 1, 2 and 3.

## Day 2: Spring Boot and Java

Goal: you can design and discuss a Spring Boot service with confidence.

1. Question bank section 2, all twelve questions, out loud.
2. Hands-on, 90 minutes: build a tiny service with one resource. Include a controller, service and repository, a request DTO with validation, a `@RestControllerAdvice` error handler, one `@Transactional` method, and one controller test. Java is not installed on this laptop, so install a JDK first, or use a machine that has one. Generate the skeleton from the Spring Initializr site.
3. Deliberately cause and fix two classic problems: an N+1 query, and a `@Transactional` method called from inside its own class.
4. Section 3, REST design.
5. Practise the mapping sentence from `INTERVIEW_PREP.md` section 7, so you can connect the Python project's structure to Spring terms without claiming the project uses Spring.

Check: explain auto-configuration, the security filter chain, transaction pitfalls and the N+1 fix without notes.

If short on time: do 1 and the first half of 2.

## Day 3: SQL Server and databases

Goal: you can troubleshoot a slow query and talk about data protection.

1. Question bank section 6, all nine questions.
2. Hands-on if you can get SQL Server Developer edition or a container: create a table with a few hundred thousand rows, run a query that scans, read the execution plan, add an index, and compare. Then look at Query Store.
3. Draw from memory: the steps for the "200 ms to 30 seconds" investigation.
4. Learn the five isolation levels and what read committed snapshot changes.
5. Be ready to say what differs between SQL Server and PostgreSQL, since PostgreSQL is listed as an advantage.

Check: clustered versus non-clustered, parameter sniffing, deadlock handling, and three ways to protect sensitive columns.

If short on time: do 1 and 3.

## Day 4: React, front end and a recorded mock

Goal: front-end questions are comfortable; you have heard yourself answer.

1. Question bank section 4, all ten questions.
2. Open the project's `frontend/src` and walk through one flow: `CopilotPage.tsx` sending a question, `api.ts` reading the event stream, `ResponseView.tsx` rendering the answer. Be able to explain each file's job.
3. Prepare the honest answer on what the front end lacks (UI tests, a state library, a router library) and what you would add first.
4. Section 5, Python, as a quick pass.
5. Record a 20-minute mock: questions 1.1, 2.1, 2.4, 4.1, 6.1 and one project question. Listen back and note where you ramble or go vague.

Check: re-render causes, `useEffect` mistakes, state management choices, token storage.

If short on time: do 1 and 5.

## Day 5: LLMs, local hosting and AI tools

Goal: you can go beyond the project to production-scale serving.

1. Question bank sections 8 and 9.
2. Re-read `architecture.md` section 5 (AI methods). For each method, be able to say the problem it solves in one sentence.
3. Learn the gap between your project and the flyer's "deploying and scaling locally hosted LLMs": your project is one user on a CPU. Prepare the answer to "how would you serve 50 users?" (question 9.1), including why a concurrency-oriented serving engine and a GPU replace Ollama on a laptop.
4. Section 10, AI-assisted development. Write your own team rules in five bullet points.
5. Prepare your answer to "how did you use AI tools to build this?" It is in `INTERVIEW_PREP.md` section 8, under leadership. Make it your own and make it true.

Check: RAG versus fine-tuning, hallucination controls, constrained decoding, quantisation, how you evaluate, and your tool policy.

If short on time: do 1 and 3.

## Day 6: cloud, pipelines, security and compliance

Goal: you can describe a deployment and its security gates, and you are exact about what you have and have not done.

1. Question bank sections 11, 12 and 13.
2. Read `DEPLOYMENT.md` section 4 and be able to redraw the diagram from memory. Learn the Azure and AWS service for each box.
3. Read `SECURITY.md`. Pick five threats you can explain with the control and the test. The "why does a localhost API need a guard" answer is a good one to have ready.
4. If you have an hour and a cloud account, deploy any small container to one managed service. Doing it once changes how you talk about it. If not, do not claim it.
5. Learn the plain-language HIPAA points in section 13. Be ready to say you would work with their compliance team.

Check: pipeline stages in order, three deployment strategies, the main web risks and their fixes, shared responsibility, what a business associate agreement is.

If short on time: do 1 and 2.

## Day 7: leadership, full mock and rest

Goal: six stories ready; one full run; then stop.

1. Write six true stories in situation, task, action, result form: a technical decision you led, a conflict, a failure, mentoring someone, a tight deadline, and a production incident. Three sentences each for the action. Section 14 shows which questions each one answers.
2. Section 15, the scenario questions, out loud.
3. Full mock, 45 minutes, recorded: opening, three application questions, three AI questions, two leadership questions, the demo, and your questions for them.
4. Choose your four questions to ask from section 16.
5. Demo check: `start.cmd --status`, ask one question, confirm the answer renders. Close everything else on the laptop. Know that `start.cmd --restart` recovers a stuck run.
6. Stop studying by the evening. Sleep matters more than one more pass, and the interview is on a shifted schedule.

Check: every red question from the week has been revisited once.

## The day itself

- Start the application 20 minutes early and ask one question so an answer is on screen.
- Have `INTERVIEW_PREP.md` section 4 open on a second screen or printed.
- Lead with the answer. If you do not know, say so and reason from what you do know.
- When they ask about a weakness in the project, agree, name it precisely, and say what you would do. The list is in `INTERVIEW_PREP.md` section 9.
- Ask your questions. A tech lead who asks nothing looks uninterested.

## One-page checklist

Tick each when you can answer without notes.

**Application development**
- [ ] Spring Boot layering, validation, error handling
- [ ] `@Transactional` and its pitfalls
- [ ] JPA N+1 and the fixes
- [ ] Spring Security for a token-based API
- [ ] REST design: status codes, versioning, idempotency, long-running work
- [ ] React re-renders, `useEffect`, state choices, performance fixes
- [ ] Slow SQL Server query investigation
- [ ] Indexes, isolation levels, deadlocks
- [ ] Protecting data in SQL Server

**AI**
- [ ] RAG versus fine-tuning
- [ ] Hallucination controls, with the project's examples
- [ ] Evaluation of an LLM feature
- [ ] Prompt injection defences
- [ ] Serving and scaling a local model for many users
- [ ] Quantisation and hardware sizing
- [ ] Team rules for AI coding assistants

**Delivery**
- [ ] Pipeline from commit to production with security gates
- [ ] Azure and AWS services for a three-tier application
- [ ] Deployment strategies and rollback
- [ ] Main web security risks and fixes
- [ ] HIPAA in plain language; what you would ask compliance

**Leadership**
- [ ] Two-minute introduction
- [ ] Six stories
- [ ] The two-weeks-versus-six answer
- [ ] Code review and mentoring approach
- [ ] Working across Colombo, Chennai and US hours

**Project**
- [ ] 30-second and two-minute pitch
- [ ] Demo run twice without notes
- [ ] Three "found it, fixed it, proved it" stories
- [ ] What the project does not show
- [ ] Known weaknesses and what you would do

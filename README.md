# Denial Management Chatbot

A local chatbot for US healthcare denial management. Ask it something like *"I have a claim from BCBS TX PPO which was denied for CO 197, how can I fix this?"* and it answers from three kinds of reference material, citing each one:

- **Denial code descriptions** (CARC, RARC, group codes) from versioned tables, cited as `[C1]`.
- **Policies and SOPs** that you have indexed, filtered to the payer, plan and date before ranking, cited as `[P1]`.
- **Your team's past fixes**: a separate table of how earlier denials were resolved, matched on the same denial code first and the same payer second, cited as `[F1]`.

Chats are saved, so you can return to them, rename them or delete them, and follow-up questions keep the payer, plan and code from earlier in the chat ("what if it was an HMO plan instead?").

> This is decision support. It never submits claims, appeals or portal requests and never changes codes. Every answer needs review before you act on it. Use synthetic or de-identified details only (`ALLOW_REAL_PHI=false`); the chat rejects messages that look like member IDs, SSNs, dates of birth or phone numbers. Local inference alone is not HIPAA compliance.

## Status (verified on this machine, 18 Dec 2026)

| Item | State |
|---|---|
| Run | `start.cmd` starts the backend (127.0.0.1:8000) and frontend (127.0.0.1:5173) |
| Backend tests | 81 passed, offline (scripted model and embedder, in-memory SQLite and Qdrant) |
| Static checks | `ruff` and `bandit` clean |
| Frontend | Typecheck clean; production build succeeds |
| Models | `qwen3.5:4b` (answers) and `bge-m3` (embeddings) through the local Ollama service |
| Evaluation | 35 labelled synthetic questions, 88/88 deterministic checks pass ([docs/evaluation_report.md](docs/evaluation_report.md)) |
| Real-model check | The example question above and an HMO follow-up were answered by `qwen3.5:4b` with no validator warnings, in about 2 minutes each (about 6 tokens per second on CPU) |
| Past fixes | 33 **synthetic** examples (`data/sample/past_fixes.csv`). Replace them with your team's de-identified history |
| Knowledge base | Synthetic payer documents and two synthetic internal SOPs. Every real CMS, X12 and payer source is BLOCKED pending licence review ([docs/source_inventory.md](docs/source_inventory.md)) |
| Code tables | 38 unverified development-sample descriptions, labelled as such in every answer. No official X12 list is loaded |

**About the example question:** no BCBS of Texas policy is indexed, because the real one has not been licence-reviewed and inventing one is not allowed. The answer therefore says so at the top, and relies on the CO-197 description, the internal SOP and the BCBS TX past fixes. Import the BCBS TX provider manual or prior-authorization policy on the Knowledge page and the next answer will cite it.

## Quick start (Windows)

```text
start.cmd
```

Then open <http://127.0.0.1:5173>.

```text
start.cmd --status      what is running, and whether the models are installed
start.cmd --restart     stop this app if it is already running, then start
stop.cmd                stop backend and frontend
```

On Linux or macOS use `python scripts/dev.py` with the same flags.

### One-time setup

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd frontend; npm.cmd install; cd ..
copy .env.example .env
ollama pull qwen3.5:4b
ollama pull bge-m3
.\.venv\Scripts\python.exe scripts\seed_demo.py                  # synthetic codes, policies, SOPs and past fixes
.\.venv\Scripts\python.exe scripts\check_environment.py --smoke  # one synthetic chat and one embedding
```

The app never downloads models itself. If Ollama is not running, start the Ollama desktop app.

## Using it

**Chat page.** Type a question naming the payer, plan and denial code. The answer streams in under five headings: what the denial means, likely causes to check, how to fix it, what worked in past fixes, and what to confirm before acting. Click any `[C#]`, `[P#]` or `[F#]` marker, or a chip under the answer, to see the exact code description, policy passage (with document number, section, effective dates and official link) or past fix. Yellow notices at the top of an answer are added by the server, not the model, for example "No Blue Cross Blue Shield of Texas PPO policy is in the knowledge base".

**Knowledge page.**

- *Past fixes:* search, add one by hand, import a CSV/XLSX, or delete. Required columns: `payer, carc, root_cause, fix_applied, outcome` (outcome is `paid`, `partially_paid`, `upheld` or `pending`). Optional: `fix_ref, plan_type, state, group_code, rarcs, category, documents_used, resolved_on, notes`. Payer names such as "BCBS TX" are normalised using `config/payers.yaml`. Files containing patient identifiers are rejected.
- *Policies & SOPs:* import an approved PDF, DOCX, TXT, MD, CSV or XLSX with its payer, plan types, states and effective dates.
- *System status:* Ollama, models, database, vector index, knowledge base and past-fix counts.

## How an answer is built

1. **Parse the question** (`services/query_parser.py`): payer (with aliases such as BCBS TX, UHC, TMHP), plan type, state, group code, CARC, RARCs, procedure codes and a labelled date of service. In a follow-up, anything not restated is taken from earlier in the chat.
2. **Look up the codes** by exact match in the code tables. Unknown codes are reported as unknown, never described from model memory.
3. **Retrieve policy and SOP passages** (`retrieval/hybrid.py`). Documents for another payer, another plan type, or not in force on the date (today if none is given) are removed first; the rest are ranked with BM25, exact-code overlap and `bge-m3` vectors, fused by reciprocal rank fusion. If two documents for the payer address the same topic, both are shown and a conflict notice is added.
4. **Find past fixes** (`services/fixes.py`). Same CARC is required. Then +4 for the same payer, +2 per shared RARC, +1.5 for the same plan type, small bonuses for shared wording and a paid outcome. Fixes from another payer or plan are labelled as such in the prompt.
5. **Write the answer** with `qwen3.5:4b`, streamed. The model sees only the material above and the previous exchange (shortened). It is told to cite everything, to treat reference text as data rather than instructions, and never to invent deadlines, phone numbers, addresses, URLs or policy numbers.
6. **Check the answer** (`services/chat.py: validate_answer`). Citations to references that were not provided are removed. Day counts, phone numbers and links that do not appear in the reference material are flagged under the answer.

If the model is unavailable, the answer lists the matched codes, passages and past fixes without a written explanation, and says so.

## Command line

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py scripts\ingest_sources.py fixes data\approved\our_fixes.csv [--replace]   # import past fixes
& $py scripts\ingest_sources.py import data\approved\policy.pdf --source BCBSTX-POLICIES --title "..." `
      --policy-number "..." --payer "Blue Cross Blue Shield of Texas" --products "PPO" --jurisdictions TX `
      --effective-from 2026-01-01 --license permitted --dry-run
& $py scripts\ingest_sources.py import-dir data\approved\sops --source INTERNAL-SOP
& $py scripts\ingest_sources.py codes carc.csv --type CARC --version 2026-11 --source X12-CARC --license licensed
& $py scripts\ingest_sources.py report [--write]          # source states; --write refreshes docs/source_inventory.md
& $py scripts\ingest_sources.py reindex [--rebuild]       # --rebuild needs the backend stopped
```

Automated download is off for every source until an authorised person sets `license_status: permitted` (or `licensed`) in `config/sources.yaml`.

## Tests and evaluation

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m pytest                                        # 81 tests, offline
& $py scripts\evaluate.py [--write]                    # 35 questions, deterministic, seconds
& $py scripts\evaluate.py --llm --only Q01,Q07,Q27     # also generate answers with the local model (about 2 min each)
& $py -m pip install -r requirements-dev.txt           # once, for the tools below
& $py -m ruff check backend scripts
& $py -m bandit -q -r backend\app scripts -c pyproject.toml --severity-level medium
cd frontend; npm.cmd run build
```

Evaluation uses an in-memory database and never touches `data/local`.

## Layout

```text
backend/app/   api/ (chat, fixes, sources, health)  services/ (chat, fixes, query_parser, health)
               retrieval/  llm/  ingestion/  security/  db/  models/  main.py  config.py
backend/tests/ pytest suite
config/        sources.yaml (source registry), payers.yaml (payer aliases, plan types), settings.yaml (tuning)
data/sample/   synthetic fixtures: past_fixes.csv, policies/, code sample, eval/questions.yaml
data/local/    ignored by git: database, vector index (backup_before_simplify/ holds the pre-simplification data)
frontend/      React + TypeScript + Vite: Chat and Knowledge pages
scripts/       dev (launcher), seed_demo, ingest_sources, evaluate, check_environment
```

## Known limitations

- **Synthetic content only.** No real payer, CMS or X12 document is indexed, and the past fixes are invented examples. Answers to real questions will mostly rely on the SOP and past fixes until real sources are imported.
- **The model can still misstate things.** In testing it once described two PPO past fixes as HMO fixes; the prompt now labels plan mismatches explicitly, but the validator does not check every sentence against its source. A citation shows where a statement came from, not that the statement is right.
- **Speed.** About 2 minutes per answer on this CPU. A GPU would cut this substantially.
- **Payer recognition is a fixed alias list** (`config/payers.yaml`). Unlisted payers are not recognised; add them there.
- **Evaluation labels were written by the developer** and have not been reviewed by an RCM analyst.
- **PHI guard is pattern-based** and cannot detect names.
- **Single user**, no sign-in. See [docs/SECURITY.md](docs/SECURITY.md) for what production needs.
- `docs/INTERVIEW_*.md` and `docs/STUDY_PLAN.md` describe the earlier case-and-appeal version of this project.

## Next steps

1. Replace `data/sample/past_fixes.csv` with your team's de-identified fixes (Knowledge page, or `ingest_sources.py fixes`).
2. Licence-review and import the payer documents your team sees most (start with BCBS TX prior authorization and the provider manual), and the official X12 CARC/RARC list.
3. Have an analyst review answers to 20–30 real (de-identified) questions and extend `data/sample/eval/questions.yaml`.

# Running and deploying

## 1. What exists today

| Item | State |
|---|---|
| Local run on Windows | Verified on 17 Dec 2026 with `start.cmd` |
| Local run on Linux or macOS | `python scripts/dev.py` is cross-platform but was not run on those systems |
| CI workflow | Written (`.github/workflows/ci.yml`); every step was run locally and passes; the workflow itself has not run on GitHub |
| Backend `Dockerfile` | Written; **not built**, because Docker is not installed on the development machine |
| Cloud deployment | **Not done.** Section 4 is a reference design, not a description of something running |
| PostgreSQL or SQL Server | **Not tested.** The ORM models use portable types and migrations exist, but only SQLite has been exercised |

## 2. Local run

```text
start.cmd               start backend and frontend, wait until both are healthy
start.cmd --restart     stop this app if it is running, then start
start.cmd --status      what is listening, and whether the models are installed
stop.cmd                stop both
```

On Linux or macOS use `python scripts/dev.py` with the same flags. The launcher:

- needs no change to the PowerShell execution policy;
- refuses to stop a process on the app ports unless it is this application;
- refuses to bind a non-loopback address without `API_TOKEN`;
- passes `--no-access-log` to Uvicorn, because the application writes its own access log without query strings.

Models are never downloaded by the app. Run `ollama pull qwen3.5:4b` and `ollama pull bge-m3` yourself.

## 3. Configuration

| Setting | Default | Purpose |
|---|---|---|
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Must be loopback unless `ALLOW_EXTERNAL_LLM=true` |
| `OLLAMA_CHAT_MODEL`, `OLLAMA_EMBED_MODEL` | `qwen3.5:4b`, `bge-m3` | Explicit tags; never changed silently |
| `OLLAMA_NUM_CTX`, `OLLAMA_NUM_PREDICT`, `OLLAMA_TEMPERATURE` | 4096, 768, 0.1 | Context, output cap, sampling |
| `OLLAMA_TIMEOUT_SECONDS`, `OLLAMA_KEEP_ALIVE` | 300, `30m` | Total generation limit; how long the model stays loaded |
| `DATABASE_URL` | SQLite file under `data/local` | Any SQLAlchemy URL |
| `QDRANT_MODE` | `local` | `local` (embedded), `server`, or `memory` |
| `API_HOST`, `API_PORT` | `127.0.0.1`, 8000 | Bind address |
| `ALLOWED_HOSTS`, `CORS_ORIGINS` | localhost values | Host and origin allowlists |
| `API_TOKEN` | empty | Bearer token; mandatory off loopback |
| `ENABLE_API_DOCS` | true | Interactive docs at `/docs` |
| `ALLOW_REAL_PHI` | false | Leave false until the environment is approved |

Tuning that is not a secret lives in `config/settings.yaml`: retrieval depths and floors, chunk sizes, seed, rate limits.

## 4. Reference design for a shared deployment

None of this is built. It is the path I would take, with the reason for each step.

```mermaid
flowchart LR
  U[Analysts] -->|HTTPS, SSO| GW[Gateway / WAF<br/>TLS, OIDC, rate limits]
  GW --> FE[Static frontend]
  GW --> API[API containers<br/>stateless, 2+]
  API --> Q[Job queue]
  Q --> W[Generation workers]
  W --> LLM[GPU model server<br/>private subnet]
  API --> DB[(Managed PostgreSQL or SQL Server)]
  API --> VS[(Qdrant server)]
  API --> OBJ[(Encrypted object storage<br/>raw snapshots, attachments)]
  ING[Scheduled ingestion job<br/>separate identity, no chat access] --> DB
  ING --> VS
```

| Concern | Change from the MVP | Azure | AWS |
|---|---|---|---|
| Identity | OIDC sign-in, roles (analyst, reviewer, admin), reviewer ID from the token instead of a text box | Entra ID | Cognito or IAM Identity Center |
| API hosting | Container image, two or more replicas, health probe on `/api/health` | Container Apps or AKS | ECS Fargate or EKS |
| Frontend | Static build behind the gateway | Static Web Apps or Front Door | S3 and CloudFront |
| Relational store | Managed database; run `alembic upgrade head` as a release step | Azure SQL (SQL Server) or Azure Database for PostgreSQL | RDS for PostgreSQL or SQL Server |
| Vector store | Qdrant server (`QDRANT_MODE=server`); applicability filter pushed into payload filters with indexes | Container with a persistent volume | Same |
| Model serving | GPU node on a private subnet; `ALLOW_EXTERNAL_LLM=true` with a private address only | GPU VM or AKS GPU pool | EC2 GPU or EKS GPU nodes |
| Generation | Queue and workers, because one chat request holds a thread for the length of a generation | Service Bus | SQS |
| Secrets | No secrets in images or `.env`; injected at runtime | Key Vault | Secrets Manager |
| Files | Encrypted object storage with versioning for raw snapshots and attachments | Blob Storage | S3 |
| Observability | Request IDs are already in logs and response headers; add metrics and traces without prompt or chat content | Application Insights | CloudWatch |
| Network | Private subnets; egress allowed only from the ingestion job to allowlisted publishers | NSG, Private Link | Security groups, VPC endpoints |

### Database note

The models use `String`, `Text`, `Integer`, `Float`, `Date`, `DateTime`, `Boolean` and `JSON`. SQLAlchemy maps `JSON` on PostgreSQL to `JSON` and on SQL Server to `NVARCHAR(max)`. Two things to check before a move: the migrations use batch mode for SQLite and should be re-generated against the target, and money columns should move from `Float` to `Numeric`.

### What breaks first at scale, and the fix

| Limit in the MVP | Fix |
|---|---|
| `eligible_versions` loads every version into Python per request | Push licence, payer, plan and date filters into SQL with indexes |
| Dense search is filtered by a list of eligible chunk IDs | Filter on indexed payload fields (payer, product, effective dates) |
| BM25 index is rebuilt in memory from all chunks | PostgreSQL full-text search or OpenSearch |
| One generation at a time | GPU model server with batching; queue and workers |
| Rate limits live in one process | Gateway limits |

## 5. Release checklist

1. `python -m pytest` passes.
2. `python scripts/evaluate.py --write` run with the target model; review status distribution and failures.
3. `ruff`, `bandit`, `pip-audit`, `npm audit` clean.
4. `python scripts/ingest_sources.py report --write` matches what was intended to be indexed.
5. Database backup taken. The schema is created with `create_all` at startup; add migrations before the first schema change on a database you need to keep.
6. `GET /api/health` shows every component as expected.

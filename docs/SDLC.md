# Software Development Lifecycle — pci-tamper-protect Python Services

> **Canonical source:** [`pcioasis-ops/docs/SDLC.md`](https://github.com/pci-tamper-protect/pcioasis-ops/blob/main/docs/SDLC.md). This copy is kept in sync for local reference. Update the source, not this file.
>
> **Scope:** All Python-based repositories under the `pci-tamper-protect` GitHub organization (~30+ repos). This template repository is the canonical starting point for new Python services.

---

## 1. Organization Topology

```
pci-tamper-protect/
├── pcioasis-ops/          # Infrastructure & ops scripts (GCP, GitHub, secrets)
│   ├── gcp/               # GCP infra, service accounts, Pub/Sub topics, Cloud Run configs
│   ├── github/            # GitHub Actions reusable workflows, org-level configs
│   └── secrets/           # dotenvx support scripts, key rotation, secret management tooling
│
├── ptp-shared-lib/        # Shared Python library
│   ├── data_models/       # Pydantic models shared across services
│   └── utils/             # Shared utilities (HTTP clients, auth helpers, logging config)
│
├── python-flask-template/ # This repo — base template for new Python services
│
└── <service-repos>/       # Individual services built on top of this template
```

**Golden rule:** If a utility, data model, or script is useful to more than one repo, it belongs in `ptp-shared-lib` (Python) or `pcioasis-ops` (infra/ops). Individual repos wrap and extend; they do not duplicate.

---

## 2. Repository Conventions

### 2.1 Naming

| Entity | Pattern | Examples |
|--------|---------|---------|
| Service repo | `<domain>[-<grouping>][-<type>]` | `e-skimming-labs`, `ptp-crawl`, `profile-accounts-api` |
| GCP service name | `<service>-[<grouping>]-[<type>]-<env>` | `profile-accounts-api-stg` |
| Types | `api` / `svc` / `data` | — |
| Groupings | `accounts` / `payments` / `subs` / etc. | — |
| Environments | `dev` / `stg` / `prd` | short abbreviations only |

### 2.2 Directory Structure

Every Python service repo should follow this layout:

```
<repo>/
├── app/                   # Flask application package  (or app_fastapi/ for FastAPI)
│   ├── __init__.py        # App factory
│   └── routes.py          # API blueprints / routers
├── agents/                # Agentic workflow scripts (if applicable)
├── deploy/                # All deployment artifacts
│   ├── cloudrun/          # Cloud Run service YAMLs, deploy scripts
│   └── cloudflare/        # Cloudflare Worker configs, zone rules (if public)
├── docs/                  # Project-specific documentation
├── tests/                 # pytest test suite
├── postman/               # Postman collections & environments
├── .env.dev               # Encrypted env vars — committed to git
├── .env.stg               # Encrypted env vars — committed to git
├── .env.prd               # Encrypted env vars — committed to git
├── .env.keys              # dotenvx private keys — NEVER commit
├── .env.example           # Plaintext template — committed to git
├── pyproject.toml         # Linting / formatting config
├── requirements.txt       # Production dependencies
├── requirements-dev.txt   # Dev/test dependencies
├── Makefile               # Developer workflow commands
└── CLAUDE.md              # Claude Code project context
```

### 2.3 Shared Library Usage

```python
# Prefer importing from ptp-shared-lib
from ptp_shared_lib.data_models import UserProfile, ScanResult
from ptp_shared_lib.utils.http import authenticated_get
from ptp_shared_lib.utils.logging import get_structured_logger

# Only define models locally if they are truly service-specific
```

Pin the version in `requirements.txt`:
```
ptp-shared-lib==<version>  # from pcioasis-operations Artifact Registry
```

---

## 3. Framework Selection

### 3.1 Flask (default)

Use Flask when:
- Building straightforward REST APIs
- Simplicity and familiarity are priorities
- The service is small to medium complexity

This template defaults to Flask 2.x. See `app/` for the reference implementation.

### 3.2 FastAPI (performance / async / typed APIs)

Use FastAPI when:
- The service is I/O-heavy and benefits from async
- Auto-generated OpenAPI docs are important
- The team prefers strict Pydantic validation at the route level
- Reference: `ptp-crawl` repo

See `app_fastapi/` in this template for the FastAPI equivalent scaffold. Key differences:
- `uvicorn` replaces `gunicorn` as the ASGI server
- Routes use `@router` decorators with Pydantic request/response models
- Dependency injection replaces Flask's `g` / `current_app`

Switch Dockerfile entrypoint:
```dockerfile
# Flask
CMD ["gunicorn", "-b", "0.0.0.0:8080", "run:app"]

# FastAPI
CMD ["uvicorn", "app_fastapi.main:app", "--host", "0.0.0.0", "--port", "8080"]
```

---

## 4. Environment & Secret Management

### 4.1 dotenvx (primary — app configuration)

All services use [dotenvx](https://dotenvx.com) with **encrypted env files committed to git**.

```bash
# Initial setup
dotenvx encrypt -f .env.dev   # encrypts in place, adds to .gitignore exception
dotenvx encrypt -f .env.stg
dotenvx encrypt -f .env.prd

# Add/update a key
dotenvx set MY_KEY my_value -f .env.dev   # encrypts and writes
dotenvx get MY_KEY -f .env.dev            # decrypts and reads

# Run with decryption
dotenvx run -- python run.py
```

**Private keys** (in `.env.keys`, never committed) must be stored as:
- `DOTENV_PRIVATE_KEY_DEV` / `_STG` / `_PRD` in GitHub Actions secrets
- `DOTENV_PRIVATE_KEY_PRD` in GCP Secret Manager for Cloud Run runtime

Reference implementation: `e-skimming-labs` repo. Support scripts: `pcioasis-ops/secrets/`.

### 4.2 GCP Secret Manager (high-sensitivity secrets)

Use GCP Secret Manager for:
- Database passwords / connection strings
- Service account keys (prefer WIF instead)
- Third-party API credentials with compliance requirements

Access patterns:
```python
# Build-time: injected into Cloud Run service as env var via --set-secrets flag
# Runtime: fetch via google-cloud-secret-manager client
from google.cloud import secretmanager
client = secretmanager.SecretManagerServiceClient()
secret = client.access_secret_version(name=f"projects/{PROJECT}/secrets/{NAME}/versions/latest")
```

### 4.3 Decision Matrix

| Data type | Scope | Storage | Committed? |
|-----------|-------|---------|-----------|
| Non-sensitive config (ports, feature flags) | Any | `.env.*` (dotenvx encrypted) | Yes |
| Service-specific secrets (JWT secrets, API keys used only by this repo) | Local | `.env.*` (dotenvx encrypted) | Yes |
| Shared secrets (credentials used by multiple repos) | Shared | GCP Secret Manager | No |
| Shared secret used at startup (to avoid SM call per request) | Shared | GCP SM → duplicated into `.env.*` at deploy | Yes (encrypted) |
| Local dev overrides | Local | `.env` (plaintext, symlink) | No |
| dotenvx private keys | Local + CI | `.env.keys` / GitHub Actions secret / GCP SM | No |

**Shared vs. local secret rule:** If a credential (database password, third-party API key, service account) is used by more than one repo, it lives in GCP Secret Manager as the source of truth. It is acceptable to copy its value into the encrypted `.env.*` at deploy time to eliminate a Secret Manager call on every service startup — but the SM entry remains the authoritative source and rotation point.

---

## 5. Deployment Architecture

### 5.1 Primary: GCP Cloud Run + Cloudflare

```
Internet → Cloudflare (WAF, DDoS, TLS) → Cloud Run (service)
                                         ↕
                                   Pub/Sub topics
                                         ↕
                                  Other services / Firestore
```

- **Cloud Run** is the default compute for all Python services
- **Cloudflare** sits in front of all public-facing endpoints (WAF, caching, TLS termination)
- Internal services (no public traffic) skip Cloudflare and use VPC connector or Cloud Run ingress=internal

### 5.2 Deployment Workflow

```bash
# From deploy/cloudrun/
./deploy.sh stg    # Build, push, deploy to staging
./deploy.sh prd    # Build, push, deploy to production
```

See `deploy/cloudrun/service.yaml.template` for the Cloud Run service definition template. Key settings:
- `--concurrency 80` (default; tune per service)
- `--min-instances 0` for non-critical services, `--min-instances 1` for latency-sensitive
- `--memory 512Mi` baseline; increase for ML/data workloads
- `--cpu 1` baseline
- Always set `--ingress internal-and-cloud-load-balancing` for Cloudflare-proxied services

### 5.3 Container Registry

All images go to GCP Artifact Registry:
```
us-central1-docker.pkg.dev/pcioasis-operations/containers/<service>:<tag>
```

Tag convention: `<git-sha>` for immutable tags; `<env>-latest` for mutable convenience tags.

### 5.4 Golden Base Images

Built and maintained in `pcioasis-ops/`. Use them as `FROM` in Dockerfiles:
```dockerfile
FROM us-central1-docker.pkg.dev/pcioasis-operations/containers/python-base:latest
```

Available: `python-base`, `alpine-base`, `go-base`, `nginx-base`, `node-base`.

### 5.5 Canary Deploys (planned)

Cloud Run supports traffic splitting natively. When implemented:
```bash
gcloud run services update-traffic <service> \
  --to-revisions=<new>=10,<current>=90 \
  --region=us-central1
```

Canary promotion thresholds will be codified in `pcioasis-ops/gcp/canary/`.

---

## 6. Real-time Updates

### 6.1 Cloud Pub/Sub (primary)

Use Pub/Sub for:
- Service-to-service event propagation
- Async processing pipelines
- Triggering Cloud Run via push subscriptions

```python
from google.cloud import pubsub_v1

publisher = pubsub_v1.PublisherClient()
topic_path = publisher.topic_path(PROJECT_ID, TOPIC_NAME)
publisher.publish(topic_path, data=json.dumps(payload).encode())
```

Topic/subscription naming: `<domain>-<event>[-<env>]`, e.g., `scan-completed-stg`.

### 6.2 Firestore (document state)

Use Firestore when:
- A service needs real-time document sync to frontend clients
- State needs to persist across Cloud Run cold starts
- The data model is document-oriented (not relational)

```python
from google.cloud import firestore
db = firestore.Client()
doc_ref = db.collection("scans").document(scan_id)
doc_ref.set({"status": "complete", "updated_at": firestore.SERVER_TIMESTAMP})
```

---

## 7. Agentic Flows

### 7.1 Architecture

```
Developer / Orchestrator (Claude)
         │
         ▼
High-level planning, reasoning, repo-wide context
         │
         ▼
Azure AI Foundry agents (lower-level, parallelizable, cost-efficient)
         │
         ▼
Tool calls: Cloud Run APIs, GCP, GitHub, external scrapers, etc.
```

### 7.2 Claude (local / high-level)

- Used via Claude Code CLI or direct API for architectural decisions, complex reasoning, code review
- Orchestrates multi-step workflows that require full project context
- Model: `claude-opus-4-7` for complex reasoning, `claude-sonnet-4-6` for speed/cost balance

### 7.3 Azure AI Foundry (scalable worker agents)

- Used for parallelizable, lower-level tasks: data extraction, classification, bulk processing
- Reference implementation: `ptp-crawl` repo
- Agent definitions live in `agents/` directory
- Keep agent prompts and tool definitions in versioned files; avoid hardcoding

### 7.4 Agent Structure in Repos

```
agents/
├── README.md              # Agent overview and usage
└── <domain>_agent.py      # Service-specific agents only
```

General-purpose agents (e.g., SDLC reviewer) live in `pcioasis-ops/agents/`, not in individual service repos.

---

## 8. Code Quality

### 8.1 Standards

| Tool | Purpose | Config |
|------|---------|--------|
| `black` | Formatting | `pyproject.toml` (line-length=88) |
| `isort` | Import ordering | `pyproject.toml` (profile=black) |
| `flake8` | Linting | `.flake8` (max-complexity=10) |
| `mypy` | Type checking | `pyproject.toml` |
| `pre-commit` | Enforcement | `.pre-commit-config.yaml` |

### 8.2 Testing

- All PRs must pass `pytest` before merge
- Target ≥80% coverage for new code (enforced via `--cov-fail-under=80` in CI)
- Use `pytest.mark.unit` / `integration` / `slow` markers
- Integration tests must hit real downstream services in `stg`; do not mock GCP clients in integration tests

### 8.3 Pre-commit

```bash
pre-commit install          # Run once after cloning
pre-commit run --all-files  # Run manually
```

Hooks run: `trailing-whitespace`, `end-of-file-fixer`, `check-yaml`, `black`, `isort`, `flake8`, `mypy`, `pytest`.

---

## 9. CI/CD Pipeline

### 9.1 GitHub Actions Workflows

| Workflow | Trigger | Steps |
|---------|---------|-------|
| `ci.yml` | PR, push to any branch | lint → test → coverage check |
| `deploy.yml` | Push to `main` | build → push image → deploy to stg |
| `promote.yml` | Manual dispatch | Deploy stg image to prd |

Reusable workflow definitions live in `pcioasis-ops/github/workflows/`.

### 9.2 GCP Authentication

Use **Workload Identity Federation** (not service account keys):
```yaml
- uses: google-github-actions/auth@v2
  with:
    workload_identity_provider: 'projects/.../locations/global/workloadIdentityPools/...'
    service_account: 'github-actions@pcioasis-operations.iam.gserviceaccount.com'
```

Setup scripts: `pcioasis-ops/gcp/setup_wif.sh` (or `setup_gh_gcp_build_permissions.sh` in this template).

### 9.3 Branch Strategy

- `main` — production-ready, branch protected, requires passing CI + 1 review
- `stg` — staging branch (optional; some repos deploy from `main` with env targeting)
- `feat/<name>`, `fix/<name>`, `chore/<name>` — short-lived feature branches

---

## 10. Observability

### 10.1 Structured Logging

```python
from ptp_shared_lib.utils.logging import get_structured_logger
logger = get_structured_logger(__name__)
logger.info("scan_started", scan_id=scan_id, target=target_url)
```

JSON-format logs are automatically ingested by Cloud Logging.

### 10.2 OpenTelemetry Tracing

Already wired in `requirements.txt`:
```
opentelemetry-api
opentelemetry-sdk
opentelemetry-instrumentation-flask  # or -fastapi
opentelemetry-exporter-gcp-trace
```

Initialize in app factory:
```python
from opentelemetry.instrumentation.flask import FlaskInstrumentor
FlaskInstrumentor().instrument_app(app)
```

### 10.3 Health Checks

Every service must expose:
- `GET /api/health` — liveness (returns 200, no dependencies checked)
- `GET /api/ready` — readiness (checks downstream deps, DB, etc.)

Cloud Run uses the health endpoint for startup probes.

---

## 11. Security Baseline

1. **Secrets:** Never commit plaintext secrets. Use dotenvx encryption or GCP Secret Manager.
2. **CORS:** Configure `CORS_ORIGINS` explicitly per environment; never use `*` in `prd`.
3. **Input validation:** Validate all external input at API boundaries using Pydantic or marshmallow.
4. **Container security:** Non-root user (`appuser`), minimal base image, no shell in prod image.
5. **Dependencies:** Run `pip audit` or `safety check` in CI to catch known CVEs.
6. **Auth:** Use GCP IAM + service identity for service-to-service calls; Cloudflare Access or JWT for user-facing APIs.

---

## 12. Updating This Document

This SDLC document is the source of truth for Python service conventions. Keep it current when:
- A new deployment pattern is adopted across 2+ repos
- A shared library API changes materially
- A new framework or tool replaces an existing one

Run the SDLC review agent (`pcioasis-ops/agents/sdlc_review.py`) periodically to flag repos that have drifted from these conventions.

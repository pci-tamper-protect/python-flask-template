# python-flask-template

Canonical base template for Python services in the `pci-tamper-protect` organization.

> **Before building:** Read [`docs/SDLC.md`](docs/SDLC.md) for org-wide conventions and [`CLAUDE.md`](CLAUDE.md) for Claude Code context.

## What's Included

- **Flask** REST API with blueprint routing and CORS (see `app_fastapi/` for FastAPI alternative)
- **dotenvx** encrypted env files committed to git (`.env.dev` / `.env.stg` / `.env.prd`)
- **GCP Cloud Run** deployment via `deploy/cloudrun/deploy.sh`
- **GitHub Actions** CI/CD (`.github/workflows/ci.yml` + `deploy.yml`)
- **PR review agent** (`agents/pr_review.py`): Azure first pass + Claude review on every PR
- **OpenTelemetry** tracing wired for GCP Cloud Trace
- **ptp-shared-lib** integration for shared data models and utilities
- pytest, Black, isort, flake8, mypy, pre-commit

## Quick Start

```bash
# Clone and set up
git clone <your-repo-url>
cd <repo>
./setup.sh

# Activate venv
source .venv/bin/activate

# Run (with dotenvx decryption)
dotenvx run -- python run.py
# or: make dev
```

API available at `http://localhost:5000/api/health`.

## Directory Structure

```
python-flask-template/
├── app/                    # Flask application (default framework)
│   ├── __init__.py         # App factory
│   └── routes.py           # Blueprints
├── app_fastapi/            # FastAPI alternative scaffold
│   ├── main.py             # App factory
│   └── routes.py           # APIRouter
├── agents/                 # Agentic workflow scripts
│   ├── README.md
│   ├── pr_review.py        # PR review (Azure first pass + Claude)
│   ├── review_backends.py  # model calls
│   └── review_strategy.py  # strategy choice + self-evaluation
├── deploy/
│   └── cloudrun/
│       ├── deploy.sh               # Build → push → deploy
│       └── service.yaml.template   # Cloud Run service definition
├── docs/
│   └── SDLC.md             # Org-wide SDLC principles (source of truth)
├── tests/                  # pytest suite
├── postman/                # Postman collection + environment
├── .github/workflows/
│   ├── ci.yml              # Lint + test on PR
│   └── deploy.yml          # Build + deploy on merge to main
├── .env.dev                # dotenvx-encrypted (committed)
├── .env.stg                # dotenvx-encrypted (committed)
├── .env.prd                # dotenvx-encrypted (committed)
├── .env.keys               # Private keys — NEVER commit (.gitignored)
├── .env.example            # Plaintext template (committed)
├── CLAUDE.md               # Claude Code project context
├── Makefile
├── pyproject.toml
├── requirements.txt
└── requirements-dev.txt
```

## Environment Management

This template uses **dotenvx with encrypted env files committed to git**. Unlike the old symlink approach, the encrypted `.env.dev/stg/prd` are safe to commit.

```bash
# Initial encryption (run once per environment)
dotenvx encrypt -f .env.dev
dotenvx encrypt -f .env.stg
dotenvx encrypt -f .env.prd

# Add or update a value
dotenvx set MY_KEY my_value -f .env.dev

# Run with automatic decryption
dotenvx run -- python run.py
dotenvx run -f .env.stg -- python run.py

# Check current values
dotenvx get MY_KEY -f .env.dev
```

Private keys (`DOTENV_PRIVATE_KEY_DEV/STG/PRD`) live in:
- **Local dev:** `.env.keys` (gitignored)
- **CI/CD:** GitHub Actions secrets
- **Cloud Run:** GCP Secret Manager (`dotenv-private-key-<env>`)

Reference: `e-skimming-labs` repo + `pcioasis-ops/secrets/` for support scripts.

## Frameworks

### Flask (default — `app/`)

Standard synchronous REST API. Start here for most services.

```bash
python run.py
# or
dotenvx run -- gunicorn -b 0.0.0.0:8080 run:app
```

### FastAPI (alternative — `app_fastapi/`)

Use for async, high-throughput services or when auto-generated OpenAPI docs matter. Reference: `ptp-crawl`.

```bash
dotenvx run -- uvicorn app_fastapi.main:app --host 0.0.0.0 --port 8080
```

To activate FastAPI as the primary app, update the Dockerfile `CMD` accordingly.

## Deployment

Primary: **GCP Cloud Run** behind **Cloudflare** for public endpoints.

```bash
# Staging (auto on merge to main via GitHub Actions)
./deploy/cloudrun/deploy.sh stg

# Production (manual, requires typed confirmation)
./deploy/cloudrun/deploy.sh prd
```

Required env vars:
```bash
export PROJECT_ID=pcioasis-operations
export SERVICE_NAME=my-service-name
export REGION=us-central1   # default
```

Container images land in:
```
us-central1-docker.pkg.dev/pcioasis-operations/containers/<service>:<git-sha>
```

### Cloudflare Integration

For public endpoints, set Cloud Run ingress to `internal-and-cloud-load-balancing` (default in `service.yaml.template`) and proxy traffic through Cloudflare. Internal services skip Cloudflare entirely.

## Development

```bash
make help          # All available targets

make install-dev   # Install dependencies (uses uv)
make test          # pytest
make test-cov      # pytest + coverage HTML report
make format        # black + isort
make lint          # flake8 + mypy
make pre-commit-install  # Install hooks (run once)
```

### Pre-commit Hooks

```bash
pre-commit install          # Run once after cloning
pre-commit run --all-files  # Run manually
```

Runs: `trailing-whitespace`, `check-yaml`, `black`, `isort`, `flake8`, `mypy`, `pytest`.

### GCP & GitHub Actions Setup

```bash
chmod +x setup_gh_gcp_build_permissions.sh
./setup_gh_gcp_build_permissions.sh
```

Sets up Workload Identity Federation, Artifact Registry permissions, and GitHub Actions secrets.

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/health` | Liveness check |
| GET | `/api/ready` | Readiness check (add downstream checks here) |
| GET | `/api/hello` | Hello world (`?name=Alice`) |
| GET | `/api/me` | Caller's account and user (Firebase ID token required) |
| POST | `/api/notes` | Example authenticated write (`{"text": "..."}`) |

All responses are JSON. Error responses: `{"error": "<message>"}`.

### Authentication

Protect user routes with `ptp_shared_lib.auth.require_firebase_auth()`; see
`/api/me` and `/api/notes` in `app/routes.py`. It verifies the Firebase ID token
in `Authorization: Bearer <token>` (signature, expiry, and a project in
`FIREBASE_AUTH_PROJECTS`) and sets `g.auth_context`:

- `ctx.account_id`: the tenant. Scope every query to it.
- `ctx.author`: use for `created_by` / `updated_by`. It names the admin when an
  admin is acting as the customer (`admin@x (act-as)`).
- `ctx.audit_fields()`: add to audit and business-event logs.

Writes (anything but GET/HEAD/OPTIONS) return 403 for a read-only act-as
session. Don't decode tokens yourself. `tests/test_auth.py` shows how to test
these routes without real tokens.

## Key Config Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `FLASK_ENV` | Environment name | `dev` |
| `FLASK_DEBUG` | Debug mode | `False` |
| `SECRET_KEY` | Flask secret | — |
| `PORT` | Server port | `5000` |
| `CORS_ORIGINS` | Allowed origins (comma-separated) | `*` (dev only) |
| `LOG_LEVEL` | Logging level | `INFO` |
| `FIREBASE_AUTH_PROJECTS` | Firebase projects whose ID tokens are accepted (comma-separated). Unset rejects every authenticated request | — |

## Shared Libraries & Ops

- **Python shared code** → [`ptp-shared-lib`](https://github.com/pci-tamper-protect/ptp-shared-lib)
- **Infra / ops scripts** → [`pcioasis-ops/gcp/`](https://github.com/pci-tamper-protect/pcioasis-ops) and `pcioasis-ops/github/`
- **Secrets tooling** → `pcioasis-ops/secrets/`

Do not duplicate models or utilities that belong in `ptp-shared-lib`.

## Real-time Patterns

- **Cloud Pub/Sub** — service-to-service events and async processing
- **Firestore** — document state that persists across Cloud Run cold starts or syncs to clients

## SDLC Review Agent

Every PR gets a review comment from `agents/pr_review.py`
(`.github/workflows/pr-review.yml`). An Azure OpenAI first pass, on credits,
lists candidate findings, and Claude writes the review and grades each one.
The agent tracks how useful the first pass is, and how people rate reviews
with 👍/👎, to choose its strategy. See [`agents/README.md`](agents/README.md).
Claude access is keyless: Workload Identity Federation, set up per repo by
pcioasis-ops `anthropic/wif-pr-review.py`. Azure needs the
`AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_API_KEY` secrets. With neither model
available, the review skips.

## Agentic Flows

- **High-level:** Claude (via Claude Code or Anthropic API) for reasoning and orchestration
- **Worker agents:** Azure AI Foundry for parallelizable tasks — see `ptp-crawl` as reference
- Agent scripts live in `agents/`

## Golden Base Images

```
us-central1-docker.pkg.dev/pcioasis-operations/containers/
  python-base   Python 3.11
  alpine-base   Runtime tools
  go-base       Go 1.24
  nginx-base    Nginx
  node-base     Node.js 18
```

Usage in Dockerfile:
```dockerfile
FROM us-central1-docker.pkg.dev/pcioasis-operations/containers/python-base:latest
```

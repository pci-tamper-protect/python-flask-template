# Claude Code — Project Context

This is the `python-flask-template` repository for the `pci-tamper-protect` organization. It is the canonical base template for all new Python services (~30+ repos).

## Key References

- **SDLC principles:** `docs/SDLC.md` — read this first for org-wide conventions
- **Shared Python library:** `ptp-shared-lib` (pcioasis-operations Artifact Registry)
- **Infra / ops scripts:** `pcioasis-ops` repo — `gcp/` and `github/` folders
- **Secrets tooling:** `pcioasis-ops/secrets/` — dotenvx support scripts
- **Reference implementations:** `e-skimming-labs` (dotenvx), `ptp-crawl` (FastAPI + Azure AI Foundry agents)

## Architecture at a Glance

```
app/              Flask application (default framework)
app_fastapi/      FastAPI alternative scaffold
agents/           Agentic workflow scripts
deploy/cloudrun/  Cloud Run service definitions and deploy scripts
docs/             Project documentation including SDLC.md
tests/            pytest suite
.env.dev/.stg/.prd  dotenvx-encrypted env files (committed to git)
```

## Environment Management

We use **dotenvx with encrypted env files**. Files `.env.dev`, `.env.stg`, `.env.prd` are encrypted and committed to git. Private keys live in `.env.keys` (never committed) and in GCP Secret Manager / GitHub Actions secrets.

- `dotenvx run -- python run.py` to run locally with decryption
- Never create plaintext `.env.*` files unless they are immediately encrypted

## Deployment

Primary target: **GCP Cloud Run** behind **Cloudflare** for public endpoints.

- Build: `docker build -t <image> .`
- Deploy: `./deploy/cloudrun/deploy.sh <env>`
- Service configs: `deploy/cloudrun/service.yaml.template`

## Framework Options

- **Flask** (default): see `app/`
- **FastAPI**: see `app_fastapi/` — use for async/high-throughput services (reference: `ptp-crawl`)

## Real-time Patterns

- **Pub/Sub**: service-to-service events and async processing
- **Firestore**: document state synced to frontend or across cold starts

## Agentic Flows

- High-level reasoning: Claude (via Claude Code or Anthropic API)
- Scalable worker agents: Azure AI Foundry (reference: `ptp-crawl`)
- Service-specific agent scripts live in `agents/`
- General-purpose agents (SDLC reviewer, etc.) live in `pcioasis-ops/agents/`

## Code Style

- Python 3.11+, Black (line-length=88), isort, flake8, mypy
- `pre-commit install` must be run after cloning
- All PRs must pass `pytest` with ≥80% coverage

## Shared Work Rule

If a function, data model, or script would be useful in >1 repo:
- Python code → `ptp-shared-lib`
- Infra/ops scripts → `pcioasis-ops`
- Never duplicate across repos

## Naming

- Environments: `dev` / `stg` / `prd` (not `development`, `staging`, `production`)
- Service names: `<service>-[<grouping>]-[<type>]-<env>` (e.g., `profile-accounts-api-stg`)

## What NOT to do

- Do not commit `.env.keys` or any unencrypted secret
- Do not add `*` to `CORS_ORIGINS` in `stg` or `prd`
- Do not duplicate data models that belong in `ptp-shared-lib`
- Do not deploy without the health endpoint passing

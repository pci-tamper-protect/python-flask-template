# Deployment

Primary deployment target: **GCP Cloud Run** with **Cloudflare** for public-facing endpoints.

## Structure

```
deploy/
├── cloudrun/
│   ├── service.yaml.template   # Cloud Run service definition template
│   └── deploy.sh               # Build, push, and deploy script
└── cloudflare/
    └── README.md               # Cloudflare integration notes
```

## Quick Deploy

```bash
# Set required env vars (or source from dotenvx)
export PROJECT_ID=pcioasis-operations
export REGION=us-central1
export SERVICE_NAME=my-service

# Deploy to staging
./deploy/cloudrun/deploy.sh stg

# Deploy to production (requires explicit confirmation)
./deploy/cloudrun/deploy.sh prd
```

## Prerequisites

1. `gcloud` CLI installed and authenticated (or WIF in CI)
2. Artifact Registry enabled: `us-central1-docker.pkg.dev/pcioasis-operations/containers`
3. Cloud Run API enabled in target project
4. Service account with `roles/run.admin` and `roles/artifactregistry.writer`

## Environment Variables

The deploy script reads from `.env.<env>` (dotenvx-decrypted) plus required overrides:

| Variable | Required | Description |
|----------|---------|-------------|
| `PROJECT_ID` | Yes | GCP project ID |
| `REGION` | Yes | Cloud Run region (default: `us-central1`) |
| `SERVICE_NAME` | Yes | Cloud Run service name |
| `IMAGE_TAG` | No | Git SHA (defaults to `git rev-parse --short HEAD`) |
| `MIN_INSTANCES` | No | Min instances (default: 0) |
| `MAX_INSTANCES` | No | Max instances (default: 10) |

## Cloudflare Integration

For public-facing services, traffic routes:
```
Internet → Cloudflare (WAF, TLS, caching) → Cloud Run (ingress=internal-and-cloud-load-balancing)
```

Configure Cloudflare:
1. Add CNAME record pointing to the Cloud Run service URL
2. Enable "Proxied" in Cloudflare DNS
3. Set Cloud Run ingress to `internal-and-cloud-load-balancing`
4. Add Cloudflare IP ranges to allowed origins if needed

See `pcioasis-ops/gcp/cloudflare/` for Terraform configs.

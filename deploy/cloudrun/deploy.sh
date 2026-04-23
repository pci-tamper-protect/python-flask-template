#!/usr/bin/env bash
# Deploy service to GCP Cloud Run.
# Usage: ./deploy/cloudrun/deploy.sh <env>   (env = dev | stg | prd)
set -euo pipefail

ENV="${1:-}"
if [[ -z "$ENV" || ! "$ENV" =~ ^(dev|stg|prd)$ ]]; then
  echo "Usage: $0 <dev|stg|prd>" >&2
  exit 1
fi

# Require explicit confirmation for production
if [[ "$ENV" == "prd" ]]; then
  read -rp "Deploying to PRODUCTION. Type 'yes' to confirm: " confirm
  [[ "$confirm" == "yes" ]] || { echo "Aborted."; exit 1; }
fi

# Load env vars (dotenvx decryption)
if command -v dotenvx &>/dev/null; then
  eval "$(dotenvx get -f ".env.${ENV}" --format shell 2>/dev/null || true)"
fi

# Required vars (can be set externally or in .env.*)
PROJECT_ID="${PROJECT_ID:?PROJECT_ID is required}"
REGION="${REGION:-us-central1}"
SERVICE_NAME="${SERVICE_NAME:?SERVICE_NAME is required}"
IMAGE_TAG="${IMAGE_TAG:-$(git rev-parse --short HEAD)}"
MIN_INSTANCES="${MIN_INSTANCES:-0}"
MAX_INSTANCES="${MAX_INSTANCES:-10}"
CPU="${CPU:-1}"
MEMORY="${MEMORY:-512Mi}"
SERVICE_ACCOUNT_EMAIL="${SERVICE_ACCOUNT_EMAIL:-}"

REGISTRY="us-central1-docker.pkg.dev/${PROJECT_ID}/containers"
IMAGE="${REGISTRY}/${SERVICE_NAME}:${IMAGE_TAG}"
MUTABLE_TAG="${REGISTRY}/${SERVICE_NAME}:${ENV}-latest"

echo "==> Building image: ${IMAGE}"
docker build \
  --file "Dockerfile.prd" \
  --tag "${IMAGE}" \
  --tag "${MUTABLE_TAG}" \
  .

echo "==> Authenticating with Artifact Registry"
gcloud auth configure-docker us-central1-docker.pkg.dev --quiet

echo "==> Pushing image"
docker push "${IMAGE}"
docker push "${MUTABLE_TAG}"

echo "==> Deploying to Cloud Run (${ENV})"
gcloud run deploy "${SERVICE_NAME}-${ENV}" \
  --image="${IMAGE}" \
  --region="${REGION}" \
  --project="${PROJECT_ID}" \
  --platform=managed \
  --concurrency=80 \
  --min-instances="${MIN_INSTANCES}" \
  --max-instances="${MAX_INSTANCES}" \
  --memory="${MEMORY}" \
  --cpu="${CPU}" \
  --timeout=300 \
  --ingress="internal-and-cloud-load-balancing" \
  --set-env-vars="FLASK_ENV=${ENV},PORT=8080" \
  --set-secrets="DOTENV_PRIVATE_KEY=dotenv-private-key-${ENV}:latest" \
  ${SERVICE_ACCOUNT_EMAIL:+--service-account="${SERVICE_ACCOUNT_EMAIL}"} \
  --no-traffic \
  --tag="${IMAGE_TAG}"

echo "==> Shifting 100% traffic to new revision"
gcloud run services update-traffic "${SERVICE_NAME}-${ENV}" \
  --region="${REGION}" \
  --project="${PROJECT_ID}" \
  --to-latest

echo "==> Deploy complete: ${SERVICE_NAME}-${ENV} @ ${IMAGE_TAG}"
gcloud run services describe "${SERVICE_NAME}-${ENV}" \
  --region="${REGION}" \
  --project="${PROJECT_ID}" \
  --format="value(status.url)"

#!/usr/bin/env bash
# Initialize and encrypt dotenvx environment files for this service.
#
# SECRET SCOPING RULE:
#   Secrets used ONLY by this repo → encrypt into .env.dev / .env.stg / .env.prd
#   Secrets shared across multiple repos → store in GCP Secret Manager
#   It's acceptable to copy a shared SM secret into the encrypted .env.* at deploy
#   time to avoid a Secret Manager call on every service startup. SM stays the
#   authoritative source for rotation; re-encrypt and redeploy after rotation.
#
# For advanced use (trufflehog secret scanning, hash auditing, GCP Secret Manager
# sync, GitHub Actions secret provisioning) use the full tooling in pcioasis-ops:
#
#   pcioasis-ops/secrets/dotenvx-converter.py  — encrypt + scan + hash
#   pcioasis-ops/secrets/setup-secrets.sh      — sync secrets to GCP / GitHub
#   pcioasis-ops/secrets/DOTENVX_QUICKSTART.md — full workflow docs
#
# Usage:
#   ./secrets_init.sh                  # Interactive setup
#   ./secrets_init.sh --skip-gcp       # Skip pushing prd key to GCP Secret Manager
#   ./secrets_init.sh --repo org/repo  # Override GitHub repo for storing prd key
set -euo pipefail

SKIP_GCP=false
GH_REPO="${GITHUB_REPOSITORY:-}"

while [[ $# -gt 0 ]]; do
  case $1 in
    --skip-gcp)   SKIP_GCP=true; shift ;;
    --repo)       GH_REPO="$2"; shift 2 ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
done

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
info()  { echo -e "${BLUE}$*${NC}"; }
ok()    { echo -e "${GREEN}✓ $*${NC}"; }
warn()  { echo -e "${YELLOW}⚠ $*${NC}"; }
error() { echo -e "${RED}✗ $*${NC}" >&2; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ---------------------------------------------------------------------------
# Check prerequisites
# ---------------------------------------------------------------------------
check_prereqs() {
  local missing=()

  if ! command -v dotenvx &>/dev/null; then
    missing+=("dotenvx  (npm install -g @dotenvx/dotenvx  or  brew install dotenvx/brew/dotenvx)")
  fi
  if ! "$SKIP_GCP" && ! command -v gcloud &>/dev/null; then
    warn "gcloud not found — will skip pushing prd key to GCP Secret Manager (or re-run with --skip-gcp)"
    SKIP_GCP=true
  fi

  if [[ ${#missing[@]} -gt 0 ]]; then
    error "Missing required tools:"
    for m in "${missing[@]}"; do error "  $m"; done
    exit 1
  fi
}

# ---------------------------------------------------------------------------
# Create env files from example if they don't exist yet
# ---------------------------------------------------------------------------
create_env_files() {
  info "Checking env files..."
  for env in dev stg prd; do
    local file=".env.${env}"
    if [[ ! -f "$file" ]]; then
      cp .env.example "$file"
      # Update FLASK_ENV to match
      sed -i.bak "s/^FLASK_ENV=.*/FLASK_ENV=${env}/" "$file" && rm -f "${file}.bak"
      # Port: Cloud Run uses 8080 for stg/prd
      if [[ "$env" != "dev" ]]; then
        sed -i.bak "s/^PORT=.*/PORT=8080/" "$file" && rm -f "${file}.bak"
        sed -i.bak "s/^FLASK_DEBUG=.*/FLASK_DEBUG=False/" "$file" && rm -f "${file}.bak"
      fi
      ok "Created ${file} from .env.example"
    else
      info "  ${file} already exists — skipping creation"
    fi
  done
}

# ---------------------------------------------------------------------------
# Encrypt env files with dotenvx
# ---------------------------------------------------------------------------
encrypt_env_files() {
  info "\nEncrypting env files with dotenvx..."

  # Check if already encrypted (dotenvx-encrypted files start with #/)
  for env in dev stg prd; do
    local file=".env.${env}"
    if head -1 "$file" 2>/dev/null | grep -q "^#/"; then
      warn "  ${file} appears already encrypted — skipping"
    else
      dotenvx encrypt -f "$file"
      ok "Encrypted ${file}"
    fi
  done
}

# ---------------------------------------------------------------------------
# Show where keys landed and what to do with them
# ---------------------------------------------------------------------------
handle_keys() {
  info "\nDotenvx key summary:"

  if [[ -f ".env.keys" ]]; then
    info "  Keys written to .env.keys (gitignored)"

    # Extract prd key for GCP / CI setup
    local prd_key
    prd_key=$(grep "DOTENV_PRIVATE_KEY_PRD" .env.keys 2>/dev/null | cut -d'=' -f2- | tr -d '"' || true)

    if [[ -n "$prd_key" ]]; then
      if ! "$SKIP_GCP"; then
        push_prd_key_to_gcp "$prd_key"
      fi
      if [[ -n "$GH_REPO" ]]; then
        push_prd_key_to_github "$prd_key" "$GH_REPO"
      else
        warn "  GitHub repo not set — to store prd key as a GitHub secret, run:"
        warn "    gh secret set DOTENV_PRIVATE_KEY_PRD --body \"\$(grep DOTENV_PRIVATE_KEY_PRD .env.keys | cut -d= -f2-)\" --repo <org/repo>"
      fi
    fi

    warn "\n  IMPORTANT: Never commit .env.keys. It's in .gitignore."
    warn "  Dev/stg keys: share via secure channel or 1Password."
    warn "  Prd key: should only live in GCP Secret Manager + GitHub Actions secrets."
  fi
}

push_prd_key_to_gcp() {
  local key="$1"
  local project="${GCP_PROJECT:-pcioasis-operations}"
  local service="${SERVICE_NAME:-$(basename "$SCRIPT_DIR")}"
  local secret_name="dotenv-private-key-prd"

  info "  Pushing prd key to GCP Secret Manager (${project} / ${secret_name})..."
  if echo -n "$key" | gcloud secrets create "$secret_name" \
      --data-file=- --project="$project" --replication-policy=automatic 2>/dev/null; then
    ok "  Created GCP secret ${secret_name}"
  elif echo -n "$key" | gcloud secrets versions add "$secret_name" \
      --data-file=- --project="$project" 2>/dev/null; then
    ok "  Updated GCP secret ${secret_name}"
  else
    warn "  Could not push to GCP Secret Manager — do it manually:"
    warn "    echo -n '<key>' | gcloud secrets create dotenv-private-key-prd --data-file=- --project=${project}"
  fi
}

push_prd_key_to_github() {
  local key="$1"
  local repo="$2"
  info "  Storing prd key as GitHub Actions secret in ${repo}..."
  if gh secret set DOTENV_PRIVATE_KEY_PRD --body "$key" --repo "$repo" 2>/dev/null; then
    ok "  GitHub secret DOTENV_PRIVATE_KEY_PRD set"
  else
    warn "  Could not set GitHub secret — do it manually:"
    warn "    gh secret set DOTENV_PRIVATE_KEY_PRD --body '<key>' --repo ${repo}"
  fi
}

# ---------------------------------------------------------------------------
# Remind about the gitignore state
# ---------------------------------------------------------------------------
verify_gitignore() {
  info "\nVerifying .gitignore..."
  local ok=true
  for pattern in ".env.keys" ".env" ; do
    if ! grep -q "^${pattern}$" .gitignore 2>/dev/null; then
      warn "  .gitignore is missing '${pattern}'"
      ok=false
    fi
  done
  for env in dev stg prd; do
    if ! grep -q "^!\.env\.${env}$" .gitignore 2>/dev/null && ! grep -q "^!\\.env\\.${env}$" .gitignore 2>/dev/null; then
      warn "  .gitignore is missing '!.env.${env}' exception — encrypted file won't be tracked"
      ok=false
    fi
  done
  $ok && ok "  .gitignore looks correct"
}

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
main() {
  echo "==> secrets_init.sh — dotenvx setup for $(basename "$SCRIPT_DIR")"
  echo "    For full tooling see pcioasis-ops/secrets/DOTENVX_QUICKSTART.md"
  echo ""

  check_prereqs
  create_env_files
  encrypt_env_files
  handle_keys
  verify_gitignore

  echo ""
  ok "Done. Next steps:"
  info "  1. Review and customise .env.dev / .env.stg / .env.prd before committing"
  info "  2. Re-run 'dotenvx encrypt -f .env.<env>' after editing any values"
  info "  3. git add .env.dev .env.stg .env.prd && git commit"
  info "  4. Share .env.keys (dev/stg entries) with team via 1Password or similar"
}

main "$@"

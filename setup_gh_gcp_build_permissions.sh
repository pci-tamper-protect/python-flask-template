#!/bin/bash

# GitHub and GCP Build Permissions Setup Script
# This script sets up the required secrets and permissions for repositories
# to pull golden base images from Artifact Registry and build their own images
# Based on the process described in pcioasis-ops/SETUP_SUMMARY.md

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
PROJECT_ID="pcioasis-operations"
REGION="us-central1"
ARTIFACT_REGISTRY="containers"
GOLDEN_BASE_REGISTRY="us-central1-docker.pkg.dev/pcioasis-operations/containers"

# Function to print colored output
print_status() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Function to check if command exists
command_exists() {
    command -v "$1" >/dev/null 2>&1
}

# Function to check prerequisites
check_prerequisites() {
    print_status "Checking prerequisites..."
    
    local missing_tools=()
    
    if ! command_exists gcloud; then
        missing_tools+=("gcloud")
    fi
    
    if ! command_exists gh; then
        missing_tools+=("gh")
    fi
    
    if ! command_exists jq; then
        missing_tools+=("jq")
    fi
    
    if [ ${#missing_tools[@]} -ne 0 ]; then
        print_error "Missing required tools: ${missing_tools[*]}"
        echo
        echo "Please install the missing tools:"
        echo "- gcloud: https://cloud.google.com/sdk/docs/install"
        echo "- gh: https://cli.github.com/"
        echo "- jq: https://stedolan.github.io/jq/"
        exit 1
    fi
    
    print_success "All prerequisites are installed"
}

# Function to authenticate with Google Cloud
authenticate_gcloud() {
    print_status "Authenticating with Google Cloud..."
    
    # Check if already authenticated
    if gcloud auth list --filter=status:ACTIVE --format="value(account)" | grep -q "@"; then
        print_success "Already authenticated with Google Cloud"
        return 0
    fi
    
    print_status "Please authenticate with Google Cloud..."
    gcloud auth login
    gcloud config set project $PROJECT_ID
    
    print_success "Google Cloud authentication complete"
}

# Function to authenticate with GitHub
authenticate_github() {
    print_status "Authenticating with GitHub..."
    
    # Check if already authenticated
    if gh auth status >/dev/null 2>&1; then
        print_success "Already authenticated with GitHub"
        return 0
    fi
    
    print_status "Please authenticate with GitHub..."
    gh auth login
    
    print_success "GitHub authentication complete"
}

# Function to get repository information
get_repo_info() {
    print_status "Getting repository information..."
    
    # Get current repository info
    REPO_OWNER=$(gh repo view --json owner --jq '.owner.login')
    REPO_NAME=$(gh repo view --json name --jq '.name')
    REPO_FULL_NAME="$REPO_OWNER/$REPO_NAME"
    
    print_success "Repository: $REPO_FULL_NAME"
    
    # Check if repository exists
    if ! gh repo view "$REPO_FULL_NAME" >/dev/null 2>&1; then
        print_error "Repository $REPO_FULL_NAME not found or not accessible"
        exit 1
    fi
}

# Function to create service account
create_service_account() {
    print_status "Creating service account for $REPO_NAME..."
    
    local sa_name="${REPO_NAME}-sa"
    local sa_email="${sa_name}@${PROJECT_ID}.iam.gserviceaccount.com"
    
    # Check if service account already exists
    if gcloud iam service-accounts describe "$sa_email" --project="$PROJECT_ID" >/dev/null 2>&1; then
        print_warning "Service account $sa_email already exists"
        SERVICE_ACCOUNT_EMAIL="$sa_email"
        return 0
    fi
    
    # Create service account
    gcloud iam service-accounts create "$sa_name" \
        --display-name="$REPO_NAME Service Account" \
        --description="Service account for $REPO_NAME to pull golden base images and build containers" \
        --project="$PROJECT_ID"
    
    SERVICE_ACCOUNT_EMAIL="$sa_email"
    print_success "Service account created: $SERVICE_ACCOUNT_EMAIL"
}

# Function to grant permissions
grant_permissions() {
    print_status "Granting permissions to service account..."
    
    # Grant Artifact Registry reader permission
    gcloud projects add-iam-policy-binding "$PROJECT_ID" \
        --member="serviceAccount:$SERVICE_ACCOUNT_EMAIL" \
        --role="roles/artifactregistry.reader"
    
    print_success "Granted Artifact Registry reader permission"
    
    # Grant Cloud Build permissions (if needed for building)
    gcloud projects add-iam-policy-binding "$PROJECT_ID" \
        --member="serviceAccount:$SERVICE_ACCOUNT_EMAIL" \
        --role="roles/cloudbuild.builds.builder"
    
    print_success "Granted Cloud Build builder permission"
    
    # Grant Storage permissions (if needed for container images)
    gcloud projects add-iam-policy-binding "$PROJECT_ID" \
        --member="serviceAccount:$SERVICE_ACCOUNT_EMAIL" \
        --role="roles/storage.objectViewer"
    
    print_success "Granted Storage object viewer permission"
}

# Function to create service account key
create_service_account_key() {
    print_status "Creating service account key..."
    
    local key_file="${REPO_NAME}-sa-key.json"
    
    # Create service account key
    gcloud iam service-accounts keys create "$key_file" \
        --iam-account="$SERVICE_ACCOUNT_EMAIL" \
        --project="$PROJECT_ID"
    
    print_success "Service account key created: $key_file"
    SERVICE_ACCOUNT_KEY_FILE="$key_file"
}

# Function to add GitHub secrets
add_github_secrets() {
    print_status "Adding secrets to GitHub repository..."
    
    # Add GCP service account key
    gh secret set GCP_SA_KEY --repo "$REPO_FULL_NAME" < "$SERVICE_ACCOUNT_KEY_FILE"
    print_success "Added GCP_SA_KEY secret to GitHub"
    
    # Add project configuration secrets
    gh secret set GCP_PROJECT_ID --repo "$REPO_FULL_NAME" --body "$PROJECT_ID"
    print_success "Added GCP_PROJECT_ID secret to GitHub"
    
    gh secret set GCP_REGION --repo "$REPO_FULL_NAME" --body "$REGION"
    print_success "Added GCP_REGION secret to GitHub"
    
    gh secret set ARTIFACT_REGISTRY --repo "$REPO_FULL_NAME" --body "$ARTIFACT_REGISTRY"
    print_success "Added ARTIFACT_REGISTRY secret to GitHub"
    
    gh secret set GOLDEN_BASE_REGISTRY --repo "$REPO_FULL_NAME" --body "$GOLDEN_BASE_REGISTRY"
    print_success "Added GOLDEN_BASE_REGISTRY secret to GitHub"
}

# Function to create GitHub Actions workflow template
create_workflow_template() {
    print_status "Creating GitHub Actions workflow template..."
    
    local workflow_dir=".github/workflows"
    local workflow_file="$workflow_dir/build-and-deploy.yml"
    
    # Create .github/workflows directory if it doesn't exist
    mkdir -p "$workflow_dir"
    
    # Create workflow file
    cat > "$workflow_file" << EOF
name: Build and Deploy with Golden Base Images

on:
  push:
    branches: [stg, main]
  pull_request:
    branches: [stg, main]

env:
  PROJECT_ID: \${{ secrets.GCP_PROJECT_ID }}
  REGION: \${{ secrets.GCP_REGION }}
  ARTIFACT_REGISTRY: \${{ secrets.ARTIFACT_REGISTRY }}
  GOLDEN_BASE_REGISTRY: \${{ secrets.GOLDEN_BASE_REGISTRY }}

jobs:
  build-and-deploy:
    runs-on: ubuntu-latest
    
    steps:
      - name: Checkout code
        uses: actions/checkout@v4

      - name: Authenticate to Google Cloud
        uses: google-github-actions/auth@v2
        with:
          credentials_json: \${{ secrets.GCP_SA_KEY }}

      - name: Set up Cloud SDK
        uses: google-github-actions/setup-gcloud@v2

      - name: Configure Docker for Artifact Registry
        run: gcloud auth configure-docker \${{ env.REGION }}-docker.pkg.dev

      - name: Build Docker image
        run: |
          # Build using golden base images
          docker build -t \${{ env.REGION }}-docker.pkg.dev/\${{ env.PROJECT_ID }}/\${{ env.ARTIFACT_REGISTRY }}/\${{ github.event.repository.name }}:\${{ github.sha }} .
          docker build -t \${{ env.REGION }}-docker.pkg.dev/\${{ env.PROJECT_ID }}/\${{ env.ARTIFACT_REGISTRY }}/\${{ github.event.repository.name }}:latest .

      - name: Push Docker image
        if: github.ref == 'refs/heads/stg' || github.ref == 'refs/heads/main'
        run: |
          docker push \${{ env.REGION }}-docker.pkg.dev/\${{ env.PROJECT_ID }}/\${{ env.ARTIFACT_REGISTRY }}/\${{ github.event.repository.name }}:\${{ github.sha }}
          docker push \${{ env.REGION }}-docker.pkg.dev/\${{ env.PROJECT_ID }}/\${{ env.ARTIFACT_REGISTRY }}/\${{ github.event.repository.name }}:latest

      - name: Deploy to Cloud Run (staging)
        if: github.ref == 'refs/heads/stg'
        run: |
          gcloud run deploy \${{ github.event.repository.name }}-stg \\
            --image=\${{ env.REGION }}-docker.pkg.dev/\${{ env.PROJECT_ID }}/\${{ env.ARTIFACT_REGISTRY }}/\${{ github.event.repository.name }}:\${{ github.sha }} \\
            --region=\${{ env.REGION }} \\
            --platform=managed \\
            --allow-unauthenticated

      - name: Deploy to Cloud Run (production)
        if: github.ref == 'refs/heads/main'
        run: |
          gcloud run deploy \${{ github.event.repository.name }}-prd \\
            --image=\${{ env.REGION }}-docker.pkg.dev/\${{ env.PROJECT_ID }}/\${{ env.ARTIFACT_REGISTRY }}/\${{ github.event.repository.name }}:\${{ github.sha }} \\
            --region=\${{ env.REGION }} \\
            --platform=managed \\
            --allow-unauthenticated
EOF

    print_success "GitHub Actions workflow created: $workflow_file"
}

# Function to create Dockerfile template
create_dockerfile_template() {
    print_status "Creating Dockerfile template..."
    
    if [ -f "Dockerfile" ]; then
        print_warning "Dockerfile already exists. Creating Dockerfile.golden-base template instead..."
        local dockerfile_name="Dockerfile.golden-base"
    else
        local dockerfile_name="Dockerfile"
    fi
    
    cat > "$dockerfile_name" << EOF
# Dockerfile using Golden Base Images
# This Dockerfile demonstrates how to use golden base images from Artifact Registry

# Use golden base image for your application type
# Available golden base images:
# - \${{ secrets.GOLDEN_BASE_REGISTRY }}/go-base:latest
# - \${{ secrets.GOLDEN_BASE_REGISTRY }}/nginx-base:latest
# - \${{ secrets.GOLDEN_BASE_REGISTRY }}/python-base:latest
# - \${{ secrets.GOLDEN_BASE_REGISTRY }}/node-base:latest
# - \${{ secrets.GOLDEN_BASE_REGISTRY }}/alpine-base:latest

# Example: Using Go golden base image
FROM \${{ secrets.GOLDEN_BASE_REGISTRY }}/go-base:latest AS builder

WORKDIR /app

# Copy go.mod and go.sum first for better caching
COPY go.mod go.sum ./

# Download dependencies
RUN go mod download

# Copy source code
COPY . .

# Build the application
RUN CGO_ENABLED=0 GOOS=linux go build -o app .

# Final stage using Alpine golden base image
FROM \${{ secrets.GOLDEN_BASE_REGISTRY }}/alpine-base:latest

WORKDIR /app

# Copy the binary from builder stage
COPY --from=builder /app/app .

# Switch to non-root user (already configured in alpine-base)
USER appuser

# Expose port
EXPOSE 8080

# Health check (already configured in alpine-base)
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \\
    CMD wget --no-verbose --tries=1 --spider http://localhost:8080/health || exit 1

# Run the application
CMD ["./app"]
EOF

    print_success "Dockerfile template created: $dockerfile_name"
}

# Function to create documentation
create_documentation() {
    print_status "Creating documentation..."
    
    cat > "GOLDEN_BASE_IMAGES.md" << EOF
# Golden Base Images Integration

This repository is configured to use golden base images from the Pcioasis Ops Artifact Registry.

## Available Golden Base Images

- **go-base**: Go services with common dependencies
- **nginx-base**: Nginx web servers with security headers
- **python-base**: Python services with common packages
- **node-base**: Node.js applications with common npm packages
- **alpine-base**: Alpine runtime with common tools

## Registry Location

\`\`\`
us-central1-docker.pkg.dev/pcioasis-operations/containers
\`\`\`

## Usage in Dockerfile

\`\`\`dockerfile
FROM us-central1-docker.pkg.dev/pcioasis-operations/containers/go-base:latest AS builder
# ... build steps ...

FROM us-central1-docker.pkg.dev/pcioasis-operations/containers/alpine-base:latest
# ... runtime steps ...
\`\`\`

## Automatic Updates

This repository is registered with the webhook system. When golden base images are updated:

1. A PR will be automatically created against the \`stg\` branch
2. The PR will update Dockerfiles to use the latest base images
3. Review and merge the PR when ready
4. The changes will be tested in staging before production

## GitHub Actions

The repository includes a GitHub Actions workflow that:

1. Authenticates with Google Cloud using the service account
2. Builds Docker images using golden base images
3. Pushes images to the project's Artifact Registry
4. Deploys to Cloud Run (staging on \`stg\`, production on \`main\`)

## Secrets Required

The following secrets are configured in GitHub:

- \`GCP_SA_KEY\`: Service account key for Artifact Registry access
- \`GCP_PROJECT_ID\`: Google Cloud project ID
- \`GCP_REGION\`: Google Cloud region
- \`ARTIFACT_REGISTRY\`: Artifact Registry repository name
- \`GOLDEN_BASE_REGISTRY\`: Golden base images registry URL

## Service Account

Service Account: \`${REPO_NAME}-sa@pcioasis-operations.iam.gserviceaccount.com\`

Permissions:
- \`roles/artifactregistry.reader\`: Pull golden base images
- \`roles/cloudbuild.builds.builder\`: Build container images
- \`roles/storage.objectViewer\`: Access container images

## Troubleshooting

### Build Failures

1. Check that the golden base image exists:
   \`\`\`bash
   gcloud artifacts docker images list us-central1-docker.pkg.dev/pcioasis-operations/containers
   \`\`\`

2. Verify service account permissions:
   \`\`\`bash
   gcloud projects get-iam-policy pcioasis-operations --flatten="bindings[].members" --filter="bindings.members:${REPO_NAME}-sa@pcioasis-operations.iam.gserviceaccount.com"
   \`\`\`

3. Test Docker authentication:
   \`\`\`bash
   gcloud auth configure-docker us-central1-docker.pkg.dev
   docker pull us-central1-docker.pkg.dev/pcioasis-operations/containers/go-base:latest
   \`\`\`

### Webhook Issues

1. Check if repository is registered in \`pcioasis-ops/webhook_receiver/dependencies.yaml\`
2. Verify webhook receiver is running: \`https://webhook-receiver-865902410536.us-central1.run.app/health\`
3. Check webhook receiver logs:
   \`\`\`bash
   gcloud logs read --service=webhook-receiver --region=us-central1
   \`\`\`
EOF

    print_success "Documentation created: GOLDEN_BASE_IMAGES.md"
}

# Function to clean up temporary files
cleanup() {
    print_status "Cleaning up temporary files..."
    
    if [ -n "$SERVICE_ACCOUNT_KEY_FILE" ] && [ -f "$SERVICE_ACCOUNT_KEY_FILE" ]; then
        rm -f "$SERVICE_ACCOUNT_KEY_FILE"
        print_success "Cleaned up service account key file"
    fi
}

# Function to display summary
show_summary() {
    echo
    print_success "Setup completed successfully!"
    echo
    echo "Repository: $REPO_FULL_NAME"
    echo "Service Account: $SERVICE_ACCOUNT_EMAIL"
    echo "Project: $PROJECT_ID"
    echo "Region: $REGION"
    echo "Artifact Registry: $ARTIFACT_REGISTRY"
    echo
    echo "Next steps:"
    echo "1. Review the generated files:"
    echo "   - .github/workflows/build-and-deploy.yml"
    echo "   - Dockerfile (or Dockerfile.golden-base)"
    echo "   - GOLDEN_BASE_IMAGES.md"
    echo
    echo "2. Customize the Dockerfile for your application"
    echo
    echo "3. Test the setup:"
    echo "   - Push to 'stg' branch to trigger staging deployment"
    echo "   - Push to 'main' branch to trigger production deployment"
    echo
    echo "4. Register with webhook system (if not already done):"
    echo "   - Add repository to pcioasis-ops/webhook_receiver/dependencies.yaml"
    echo
    echo "5. Monitor deployments:"
    echo "   - Check GitHub Actions: https://github.com/$REPO_FULL_NAME/actions"
    echo "   - Check Cloud Run: https://console.cloud.google.com/run"
    echo
}

# Function to handle errors
handle_error() {
    print_error "Setup failed. Cleaning up..."
    cleanup
    exit 1
}

# Set up error handling
trap handle_error ERR

# Main function
main() {
    echo "GitHub and GCP Build Permissions Setup"
    echo "======================================"
    echo
    echo "This script will set up the required secrets and permissions for"
    echo "pulling golden base images from Artifact Registry and building containers."
    echo
    
    # Check prerequisites
    check_prerequisites
    
    # Authenticate with services
    authenticate_gcloud
    authenticate_github
    
    # Get repository information
    get_repo_info
    
    # Create service account and grant permissions
    create_service_account
    grant_permissions
    
    # Create service account key
    create_service_account_key
    
    # Add GitHub secrets
    add_github_secrets
    
    # Create templates and documentation
    create_workflow_template
    create_dockerfile_template
    create_documentation
    
    # Clean up temporary files
    cleanup
    
    # Show summary
    show_summary
}

# Run main function
main "$@"

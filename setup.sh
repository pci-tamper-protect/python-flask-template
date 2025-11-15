#!/bin/bash

# Python Flask API Template - Setup Script
# This script helps set up secrets and environment configuration

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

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

# Function to generate random string
generate_random_string() {
    local length=${1:-32}
    openssl rand -hex $((length / 2))
}

# Function to check if command exists
command_exists() {
    command -v "$1" >/dev/null 2>&1
}

# Function to create .env file
create_env_file() {
    print_status "Creating .env file..."
    
    if [ -f .env ]; then
        print_warning ".env file already exists. Creating backup..."
        cp .env .env.backup.$(date +%Y%m%d_%H%M%S)
    fi
    
    cat > .env << EOF
# Flask Configuration
FLASK_ENV=development
FLASK_DEBUG=True
SECRET_KEY=$(generate_random_string 32)
PORT=5000

# Database Configuration (uncomment and configure as needed)
# DB_NAME=flaskapp
# DB_USER=postgres
# DB_PASSWORD=$(generate_random_string 16)
# DB_HOST=localhost
# DB_PORT=5432

# Redis Configuration (uncomment and configure as needed)
# REDIS_URL=redis://localhost:6379/0

# External API Keys (uncomment and configure as needed)
# API_KEY=your_api_key_here
# JWT_SECRET=$(generate_random_string 32)

# Logging Configuration
LOG_LEVEL=INFO
LOG_FILE=logs/app.log
EOF
    
    print_success ".env file created successfully"
}

# Function to create secrets directory structure
create_secrets_structure() {
    print_status "Creating secrets directory structure..."
    
    mkdir -p secrets/{dev,prod,staging}
    mkdir -p logs
    
    # Create .gitkeep files to maintain directory structure
    touch secrets/.gitkeep
    touch secrets/dev/.gitkeep
    touch secrets/prod/.gitkeep
    touch secrets/staging/.gitkeep
    touch logs/.gitkeep
    
    print_success "Secrets directory structure created"
}

# Function to create secrets.yml template
create_secrets_yml() {
    print_status "Creating secrets.yml template..."
    
    if [ -f secrets.yml ]; then
        print_warning "secrets.yml already exists. Creating backup..."
        cp secrets.yml secrets.yml.backup.$(date +%Y%m%d_%H%M%S)
    fi
    
    cat > secrets.yml << EOF
# Secrets Configuration Template
# This is a template file - copy to environment-specific files
# Use secrets.dev.yml, secrets.stg.yml, secrets.prd.yml for each environment
# These files should be kept secure and not committed to version control

# These secrets already exist in secrets manager 
# We need to grant access to our new role, eg role bindings
existing:
  - secret_name: database_password
     secret_hash: "existing_db_password_hash_here"
  - secret_name: api_key_production
     secret_hash: "existing_production_api_key_hash_here"
  - secret_name: ssl_certificate
     secret_hash: "existing_ssl_cert_hash_here"

# These need to be copied into secrets manager
new_references:
  - secret_name: jwt_secret
     secret_hash: "new_jwt_secret_hash_here"
  - secret_name: encryption_key
     secret_hash: "new_encryption_key_hash_here"
  - secret_name: session_secret
     secret_hash: "new_session_secret_hash_here"

# These secrets are generated and added to secrets manager
new_secrets:
  - secret_name: redis_password
     secret_hash: "new_redis_password_hash_here"
  - secret_name: external_api_key
     secret_hash: "your_external_api_key_here"
  - secret_name: email_service_key
     secret_hash: "your_email_service_key_here"
  - secret_name: payment_gateway_key
     secret_hash: "your_payment_gateway_key_here"

# Secret management instructions:
# 1. Copy this file to secrets.dev.yml, secrets.stg.yml, secrets.prd.yml
# 2. Replace all placeholder values with actual secrets for each environment
# 3. Use strong, unique passwords and keys
# 4. Store environment-specific files securely (not in version control)
# 5. Use environment variables or secret management tools in production
# 6. Rotate secrets regularly
# 7. Use different secrets for each environment
EOF
    
    print_success "secrets.yml template created"
}

# Function to create environment-specific files
create_env_files() {
    print_status "Creating environment-specific files..."
    
    # Create .env files
    local envs=("dev" "stg" "prd")
    for env in "${envs[@]}"; do
        if [ ! -f "env.$env" ]; then
            print_status "Creating env.$env..."
            cp env.example "env.$env"
            print_success "env.$env created"
        else
            print_warning "env.$env already exists"
        fi
    done
}

# Function to set up initial symlinks
setup_symlinks() {
    print_status "Setting up initial symlinks..."
    
    # Set default environment to dev
    local default_env="dev"
    
    # Create symlinks
    ln -sf "Dockerfile.$default_env" "Dockerfile"
    ln -sf "docker-compose.$default_env.yml" "docker-compose.yml"
    ln -sf "env.$default_env" ".env"
    ln -sf "secrets.$default_env.yml" "secrets.yml"
    
    print_success "Initial symlinks created (default: $default_env)"
    print_status "Use './switch_env.sh <env>' to switch environments"
}

# Function to create environment-specific secret files
create_env_secrets() {
    print_status "Creating environment-specific secret files..."
    
    # Create development secrets
    if [ ! -f secrets.dev.yml ]; then
        print_status "Creating secrets.dev.yml..."
        cat > secrets.dev.yml << EOF
# Development Environment Secrets
# Copy from secrets.yml template and customize for development

# These secrets already exist in secrets manager 
# We need to grant access to our new role, eg role bindings
existing:
  - secret_name: database_password
     secret_hash: "dev_existing_db_password_hash_here"
  - secret_name: api_key_production
     secret_hash: "dev_existing_production_api_key_hash_here"
  - secret_name: ssl_certificate
     secret_hash: "dev_existing_ssl_cert_hash_here"

# These need to be copied into secrets manager
new_references:
  - secret_name: jwt_secret
     secret_hash: "dev_jwt_secret_hash_here"
  - secret_name: encryption_key
     secret_hash: "dev_encryption_key_hash_here"
  - secret_name: session_secret
     secret_hash: "dev_session_secret_hash_here"

# These secrets are generated and added to secrets manager
new_secrets:
  - secret_name: redis_password
     secret_hash: "dev_redis_password_hash_here"
  - secret_name: external_api_key
     secret_hash: "dev_external_api_key_here"
  - secret_name: email_service_key
     secret_hash: "dev_email_service_key_here"
  - secret_name: payment_gateway_key
     secret_hash: "dev_payment_gateway_key_here"

# Development-specific secrets
development:
  - secret_name: dev_database_url
     secret_hash: "postgresql://dev_user:dev_pass@localhost:5432/dev_db"
  - secret_name: dev_api_key
     secret_hash: "dev_api_key_here"
  - secret_name: dev_debug_token
     secret_hash: "dev_debug_token_here"
EOF
        print_success "secrets.dev.yml created"
    else
        print_warning "secrets.dev.yml already exists"
    fi
    
    # Create staging secrets
    if [ ! -f secrets.stg.yml ]; then
        print_status "Creating secrets.stg.yml..."
        cat > secrets.stg.yml << EOF
# Staging Environment Secrets
# Copy from secrets.yml template and customize for staging

# These secrets already exist in secrets manager 
# We need to grant access to our new role, eg role bindings
existing:
  - secret_name: database_password
     secret_hash: "stg_existing_db_password_hash_here"
  - secret_name: api_key_production
     secret_hash: "stg_existing_production_api_key_hash_here"
  - secret_name: ssl_certificate
     secret_hash: "stg_existing_ssl_cert_hash_here"

# These need to be copied into secrets manager
new_references:
  - secret_name: jwt_secret
     secret_hash: "stg_jwt_secret_hash_here"
  - secret_name: encryption_key
     secret_hash: "stg_encryption_key_hash_here"
  - secret_name: session_secret
     secret_hash: "stg_session_secret_hash_here"

# These secrets are generated and added to secrets manager
new_secrets:
  - secret_name: redis_password
     secret_hash: "stg_redis_password_hash_here"
  - secret_name: external_api_key
     secret_hash: "stg_external_api_key_here"
  - secret_name: email_service_key
     secret_hash: "stg_email_service_key_here"
  - secret_name: payment_gateway_key
     secret_hash: "stg_payment_gateway_key_here"

# Staging-specific secrets
staging:
  - secret_name: staging_database_url
     secret_hash: "postgresql://staging_user:staging_pass@staging-db:5432/staging_db"
  - secret_name: staging_api_key
     secret_hash: "staging_api_key_here"
  - secret_name: staging_monitoring_key
     secret_hash: "staging_monitoring_key_here"
EOF
        print_success "secrets.stg.yml created"
    else
        print_warning "secrets.stg.yml already exists"
    fi
    
    # Create prd secrets
    if [ ! -f secrets.prd.yml ]; then
        print_status "Creating secrets.prd.yml..."
        cat > secrets.prd.yml << EOF
# Production Environment Secrets
# Copy from secrets.yml template and customize for prd

# These secrets already exist in secrets manager 
# We need to grant access to our new role, eg role bindings
existing:
  - secret_name: database_password
     secret_hash: "prod_existing_db_password_hash_here"
  - secret_name: api_key_production
     secret_hash: "prod_existing_production_api_key_hash_here"
  - secret_name: ssl_certificate
     secret_hash: "prod_existing_ssl_cert_hash_here"

# These need to be copied into secrets manager
new_references:
  - secret_name: jwt_secret
     secret_hash: "prod_jwt_secret_hash_here"
  - secret_name: encryption_key
     secret_hash: "prod_encryption_key_hash_here"
  - secret_name: session_secret
     secret_hash: "prod_session_secret_hash_here"

# These secrets are generated and added to secrets manager
new_secrets:
  - secret_name: redis_password
     secret_hash: "prod_redis_password_hash_here"
  - secret_name: external_api_key
     secret_hash: "prod_external_api_key_here"
  - secret_name: email_service_key
     secret_hash: "prod_email_service_key_here"
  - secret_name: payment_gateway_key
     secret_hash: "prod_payment_gateway_key_here"

# Production-specific secrets
prd:
  - secret_name: prd_database_url
     secret_hash: "postgresql://prd_user:prd_pass@prd-db:5432/prd_db"
  - secret_name: prd_api_key
     secret_hash: "prd_api_key_here"
  - secret_name: prd_monitoring_key
     secret_hash: "prd_monitoring_key_here"
  - secret_name: prd_backup_key
     secret_hash: "prd_backup_key_here"
EOF
        print_success "secrets.prd.yml created"
    else
        print_warning "secrets.prd.yml already exists"
    fi
}

# Function to validate config.yml
validate_config() {
    print_status "Validating config.yml..."
    
    if [ -f config.yml ]; then
        # Check if PyYAML is available for validation
        if python3 -c "import yaml" 2>/dev/null; then
            python3 -c "
import yaml
try:
    with open('config.yml', 'r') as f:
        config = yaml.safe_load(f)
    print('✓ config.yml is valid YAML')
    
    # Check required fields
    required_fields = ['app.name', 'server.port', 'logging.level']
    for field in required_fields:
        keys = field.split('.')
        current = config
        try:
            for key in keys:
                current = current[key]
            print(f'✓ Required field {field} is present')
        except (KeyError, TypeError):
            print(f'⚠ Warning: Required field {field} is missing')
            
except yaml.YAMLError as e:
    print(f'✗ Error in config.yml: {e}')
    exit(1)
except Exception as e:
    print(f'✗ Error validating config.yml: {e}')
    exit(1)
"
        else
            print_warning "PyYAML not available for config validation"
        fi
    else
        print_warning "config.yml not found"
    fi
}

# Function to set up pre-commit hooks
setup_pre_commit() {
    print_status "Setting up pre-commit hooks..."
    
    if command_exists pre-commit; then
        pre-commit install
        print_success "Pre-commit hooks installed"
    else
        print_warning "pre-commit not found. Install it with: pip install pre-commit"
    fi
}

# Function to create virtual environment with uv
create_virtual_env() {
    print_status "Creating virtual environment with uv..."
    
    # Check if uv is installed
    if ! command_exists uv; then
        print_status "Installing uv..."
        curl -LsSf https://astral.sh/uv/install.sh | sh
        export PATH="$HOME/.cargo/bin:$PATH"
    fi
    
    if [ ! -d .venv ]; then
        uv venv
        print_success "Virtual environment created with uv"
        
        print_status "Installing dependencies with uv..."
        uv pip install -r requirements.txt
        uv pip install -r requirements-dev.txt
        print_success "Dependencies installed with uv"
    else
        print_warning "Virtual environment already exists"
    fi
}

# Function to create development database (if needed)
setup_database() {
    print_status "Setting up development database..."
    
    # Check if PostgreSQL is available
    if command_exists psql; then
        print_status "PostgreSQL found. You can uncomment database configuration in docker-compose.dev.yml"
    else
        print_warning "PostgreSQL not found. Install it or use Docker for database services"
    fi
}

# Function to run initial tests
run_tests() {
    print_status "Running initial tests..."
    
    if [ -d venv ]; then
        source venv/bin/activate
        python -m pytest tests/ -v
        print_success "Tests completed successfully"
    else
        print_warning "Virtual environment not found. Run setup first"
    fi
}

# Function to display next steps
show_next_steps() {
    echo
    print_success "Setup completed! Next steps:"
    echo
    echo "1. Activate virtual environment:"
    echo "   source .venv/bin/activate"
    echo
    echo "2. Switch environments (optional):"
    echo "   ./switch_env.sh dev    # Development (default)"
    echo "   ./switch_env.sh stg    # Staging"
    echo "   ./switch_env.sh prd    # Production"
    echo
    echo "3. Review and customize .env file:"
    echo "   cat .env"
    echo
    echo "4. Review and customize environment-specific secrets:"
    echo "   cat secrets.dev.yml"
    echo "   cat secrets.stg.yml"
    echo "   cat secrets.prd.yml"
    echo
    echo "5. Review and customize config.yml:"
    echo "   cat config.yml"
    echo
    echo "6. Start development server:"
    echo "   python run.py"
    echo "   OR"
    echo "   docker-compose up --build"
    echo
    echo "7. Run tests:"
    echo "   pytest"
    echo
    echo "8. Import Postman collection:"
    echo "   Import postman/Python_Flask_API_Template.postman_collection.json"
    echo
    echo "9. Set up pre-commit hooks:"
    echo "   pre-commit install"
    echo
}

# Main setup function
main() {
    echo "Python Flask API Template - Setup Script"
    echo "========================================"
    echo
    
    # Check if we're in the right directory
    if [ ! -f "run.py" ]; then
        print_error "Please run this script from the project root directory"
        exit 1
    fi
    
    # Create necessary files and directories
    create_env_file
    create_secrets_structure
    create_secrets_yml
    create_env_secrets
    create_env_files
    setup_symlinks
    validate_config
    create_virtual_env
    setup_pre_commit
    setup_database
    
    # Run tests if virtual environment exists
    if [ -d venv ]; then
        run_tests
    fi
    
    show_next_steps
}

# Run main function
main "$@"

#!/bin/bash

# Python Flask API Template - Setup Script
# This script helps set up environment configuration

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


# Function to create environment-specific files
create_env_files() {
    print_status "Creating environment-specific files..."
    
    # Create .env files
    local envs=("dev" "stg" "prd")
    for env in "${envs[@]}"; do
        if [ ! -f ".env.$env" ]; then
            print_status "Creating .env.$env..."
            cp .env.example ".env.$env"
            print_success ".env.$env created"
        else
            print_warning ".env.$env already exists"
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
    ln -sf ".env.$default_env" ".env"

    print_success "Initial symlinks created (default: $default_env)"
    print_status "Use './switch_env.sh <env>' to switch environments"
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
    echo "4. Start development server:"
    echo "   python run.py"
    echo "   OR"
    echo "   docker-compose up --build"
    echo
    echo "5. Run tests:"
    echo "   pytest"
    echo
    echo "6. Import Postman collection:"
    echo "   Import postman/Python_Flask_API_Template.postman_collection.json"
    echo
    echo "7. Set up pre-commit hooks:"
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
    create_env_files
    setup_symlinks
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

#!/bin/bash

# Environment Switching Utility
# This script switches between different environments by updating symlinks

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

# Function to show usage
show_usage() {
    echo "Usage: $0 <environment>"
    echo ""
    echo "Available environments:"
    echo "  dev  - Development environment"
    echo "  stg  - Staging environment"
    echo "  prd  - Production environment"
    echo ""
    echo "Examples:"
    echo "  $0 dev"
    echo "  $0 stg"
    echo "  $0 prd"
    echo ""
    echo "This script will update the following symlinks:"
    echo "  Dockerfile -> Dockerfile.<env>"
    echo "  docker-compose.yml -> docker-compose.<env>.yml"
    echo "  .env -> env.<env>"
    echo "  secrets.yml -> secrets.<env>.yml"
}

# Function to check if file exists
check_file_exists() {
    local file="$1"
    if [ ! -f "$file" ]; then
        print_error "File $file does not exist"
        return 1
    fi
    return 0
}

# Function to create symlink
create_symlink() {
    local target="$1"
    local link="$2"
    
    # Remove existing symlink or file if it exists
    if [ -L "$link" ] || [ -f "$link" ]; then
        print_status "Removing existing $link"
        rm -f "$link"
    fi
    
    # Create new symlink
    print_status "Creating symlink: $link -> $target"
    ln -s "$target" "$link"
    print_success "Symlink created: $link -> $target"
}

# Function to switch environment
switch_environment() {
    local env="$1"
    
    print_status "Switching to $env environment..."
    
    # Check if environment files exist
    local files_to_check=(
        "Dockerfile.$env"
        "docker-compose.$env.yml"
        "env.$env"
        "secrets.$env.yml"
    )
    
    for file in "${files_to_check[@]}"; do
        if ! check_file_exists "$file"; then
            print_error "Cannot switch to $env environment: missing $file"
            print_status "Run './setup.sh' to create missing environment files"
            exit 1
        fi
    done
    
    # Create symlinks
    create_symlink "Dockerfile.$env" "Dockerfile"
    create_symlink "docker-compose.$env.yml" "docker-compose.yml"
    create_symlink "env.$env" ".env"
    create_symlink "secrets.$env.yml" "secrets.yml"
    
    print_success "Successfully switched to $env environment!"
    echo ""
    print_status "Current symlinks:"
    ls -la Dockerfile docker-compose.yml .env secrets.yml 2>/dev/null || true
    echo ""
    print_status "Next steps:"
    echo "  1. Review and customize .env file: cat .env"
    echo "  2. Review and customize secrets.yml: cat secrets.yml"
    echo "  3. Start the application:"
    echo "     - Direct: python run.py"
    echo "     - Docker: docker-compose up --build"
}

# Function to show current environment
show_current_environment() {
    print_status "Current environment configuration:"
    echo ""
    
    local files=("Dockerfile" "docker-compose.yml" ".env" "secrets.yml")
    for file in "${files[@]}"; do
        if [ -L "$file" ]; then
            local target=$(readlink "$file")
            print_success "$file -> $target"
        elif [ -f "$file" ]; then
            print_warning "$file exists but is not a symlink"
        else
            print_error "$file does not exist"
        fi
    done
}

# Main function
main() {
    # Check if we're in the right directory
    if [ ! -f "run.py" ]; then
        print_error "Please run this script from the project root directory"
        exit 1
    fi
    
    # Handle arguments
    if [ $# -eq 0 ]; then
        show_current_environment
        echo ""
        show_usage
        exit 1
    fi
    
    local env="$1"
    
    # Validate environment
    case "$env" in
        dev|stg|prd)
            switch_environment "$env"
            ;;
        *)
            print_error "Invalid environment: $env"
            echo ""
            show_usage
            exit 1
            ;;
    esac
}

# Run main function
main "$@"


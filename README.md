# Python Flask API Template

A comprehensive Python Flask API template with testing, linting, Docker support, and golden base image integration.

## Features

- 🚀 **Flask API** with CORS support and structured routing
- 🧪 **pytest** for unit testing with coverage reports
- 🔍 **Code Quality** with Black, isort, flake8, and mypy
- 🐳 **Docker** support for development and production
- 📦 **Docker Compose** for easy local development
- 📋 **Postman Collection** for API testing
- ⚡ **Pre-commit hooks** for code quality
- 📝 **Makefile** for common development tasks
- 🏗️ **Golden Base Images** integration with Pcioasis Ops

## Quick Start

### 1. Clone and Setup

```bash
# Clone the repository
git clone <your-repo-url>
cd python-template-repo

# Run the setup script
chmod +x setup.sh
./setup.sh
```

### 2. Set Up GitHub and GCP Build Permissions

```bash
# Set up permissions for golden base images and container builds
chmod +x setup_gh_gcp_build_permissions.sh
./setup_gh_gcp_build_permissions.sh
```

This script will:
- Create a Google Cloud service account for your repository
- Grant necessary permissions for Artifact Registry access
- Add required secrets to your GitHub repository
- Create GitHub Actions workflow templates
- Generate Dockerfile templates using golden base images
- Create documentation for the setup

### 3. Activate Virtual Environment

```bash
source .venv/bin/activate
```

### 4. Switch Environment (Optional)

```bash
# Switch to different environments
./switch_env.sh dev    # Development (default)
./switch_env.sh stg    # Staging
./switch_env.sh prd    # Production

# Check current environment
./switch_env.sh
```

### 5. Start Development Server

```bash
# Option 1: Direct Python
python run.py

# Option 2: Docker Compose (uses current environment)
docker-compose up --build
```

### 5. Test the API

Visit `http://localhost:5000/api/health` or import the Postman collection from `postman/` directory.

## Project Structure

```
python-template-repo/
├── app/                    # Flask application
│   ├── __init__.py        # App factory
│   └── routes.py          # API routes
├── tests/                  # Test files
│   ├── conftest.py        # Test configuration
│   ├── test_app.py        # App tests
│   └── test_routes.py     # Route tests
├── postman/               # Postman collections
│   ├── Python_Flask_API_Template.postman_collection.json
│   └── Python_Flask_API_Environment.postman_environment.json
├── Dockerfile.*           # Environment-specific Dockerfiles
├── docker-compose.*.yml    # Environment-specific compose files
├── .env.example           # dotenvx env template
├── .env.dev               # Development env (dotenvx)
├── .env.stg               # Staging env (dotenvx)
├── .env.prd               # Production env (dotenvx)
├── requirements.txt       # Production dependencies
├── requirements-dev.txt   # Development dependencies
├── setup.sh              # Setup script
├── switch_env.sh         # Environment switching utility
├── Makefile              # Development tasks
└── README.md             # This file
```

## Environment Management

The template uses a symlink-based environment switching system for easy management of different environments.

### Environment Files

Each environment has its own set of configuration files:

- **Development (`dev`)**: `Dockerfile.dev`, `docker-compose.dev.yml`, `.env.dev`
- **Staging (`stg`)**: `Dockerfile.stg`, `docker-compose.stg.yml`, `.env.stg`
- **Production (`prd`)**: `Dockerfile.prd`, `docker-compose.prd.yml`, `.env.prd`

### Switching Environments

Use the `switch_env.sh` utility to switch between environments:

```bash
# Switch to development (default)
./switch_env.sh dev

# Switch to staging
./switch_env.sh stg

# Switch to production
./switch_env.sh prd

# Check current environment
./switch_env.sh
```

This updates the following symlinks:
- `Dockerfile` → `Dockerfile.<env>`
- `docker-compose.yml` → `docker-compose.<env>.yml`
- `.env` → `.env.<env>`

### Package Management with uv

The template uses `uv` for fast Python package management:

```bash
# Install dependencies
uv pip install -r requirements.txt
uv pip install -r requirements-dev.txt

# Add new dependency
uv pip install package-name

# Update dependencies
uv pip install -r requirements.txt --upgrade
```

## Development

### Available Commands

Use the Makefile for common tasks:

```bash
# Show all available commands
make help

# Install dependencies
make install-dev

# Run tests
make test

# Run tests with coverage
make test-cov

# Format code
make format

# Run linting
make lint

# Clean temporary files
make clean

# Run development server
make dev

# Run staging server
make stg

# Run production server
make prd

# Switch environments
make switch-dev
make switch-stg
make switch-prd
```

### Code Quality

The project includes several tools for maintaining code quality:

- **Black**: Code formatting
- **isort**: Import sorting
- **flake8**: Linting
- **mypy**: Type checking
- **pytest**: Testing with coverage

### Pre-commit Hooks

Install pre-commit hooks to automatically run quality checks:

```bash
make pre-commit-install
```

### Testing

Run tests with:

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=app --cov-report=html

# Run specific test file
pytest tests/test_routes.py

# Run with verbose output
pytest -v
```

## Docker

### Development

```bash
# Build and run development environment
docker-compose -f docker-compose.dev.yml up --build

# Run in background
docker-compose -f docker-compose.dev.yml up -d

# View logs
docker-compose -f docker-compose.dev.yml logs -f
```

### Production

```bash
# Build and run production environment
docker-compose up --build

# Run in background
docker-compose up -d
```

### Manual Docker Commands

```bash
# Build production image
docker build -f Dockerfile -t python-flask-api .

# Build development image
docker build -f Dockerfile.dev -t python-flask-api-dev .

# Run container
docker run -p 5000:5000 --env-file .env python-flask-api
```

## API Endpoints

### Health Check
- **GET** `/api/health` - Check API health status

### Hello World
- **GET** `/api/hello` - Simple hello endpoint
- **GET** `/api/hello?name=Alice` - Hello with custom name

### Users
- **GET** `/api/users` - Get all users
- **POST** `/api/users` - Create a new user

### Error Handling
- **404** - Endpoint not found
- **500** - Internal server error

## Configuration Management

All configuration and secrets are managed via [dotenvx](https://dotenvx.com/) using per-environment `.env` files.

### Environment Files

| File | Purpose |
|------|---------|
| `.env.example` | Template — committed to version control |
| `.env.dev` | Development config and secrets |
| `.env.stg` | Staging config and secrets |
| `.env.prd` | Production config and secrets |

```bash
# Example .env.dev
FLASK_ENV=dev
FLASK_DEBUG=True
SECRET_KEY=dev-secret-key-change-me
PORT=5000
CORS_ORIGINS=http://localhost:3000,http://localhost:8080
LOG_LEVEL=DEBUG
```

The active environment is symlinked to `.env` by `switch_env.sh`.

### Setup Script

The `setup.sh` script helps you:

1. Create `.env` file with generated values
2. Create environment-specific `.env.*` files from `.env.example`
3. Set up virtual environment
4. Install dependencies
5. Run initial tests

### Customizing Environment Variables

Copy `.env.example` and customize per environment:

```bash
cp .env.example .env.dev
```

## Golden Base Images Integration

This template is integrated with the Pcioasis Ops golden base image system, which provides:

### Available Golden Base Images

- **python-base**: Python 3.11 with common packages (Flask, FastAPI, pytest, etc.)
- **alpine-base**: Alpine runtime with common tools (curl, wget, bash, etc.)
- **go-base**: Go 1.24 with common dependencies
- **nginx-base**: Nginx with security headers and optimizations
- **node-base**: Node.js 18 with common npm packages

### Benefits

- **Faster Builds**: Pre-installed dependencies reduce build time
- **Consistent Security**: All base images have security patches and configurations
- **Automatic Updates**: Webhook system creates PRs when base images are updated
- **Reduced Duplication**: Common dependencies are cached in base images

### Usage

The `setup_gh_gcp_build_permissions.sh` script creates:

1. **Service Account**: For Artifact Registry access
2. **GitHub Secrets**: Required for CI/CD
3. **GitHub Actions Workflow**: Automated build and deployment
4. **Dockerfile Template**: Using golden base images
5. **Documentation**: Complete setup guide

### Registry Location

```
us-central1-docker.pkg.dev/pcioasis-operations/containers
```

### Example Dockerfile

```dockerfile
# Use Python golden base image
FROM us-central1-docker.pkg.dev/pcioasis-operations/containers/python-base:latest

WORKDIR /app

# Copy requirements and install additional packages
COPY requirements.txt .
RUN pip install -r requirements.txt

# Copy application code
COPY . .

# Switch to non-root user (pre-configured in base image)
USER appuser

# Expose port
EXPOSE 8080

# Run application
CMD ["python", "run.py"]
```

## Testing with Postman

1. Import the collection: `postman/Python_Flask_API_Template.postman_collection.json`
2. Import the environment: `postman/Python_Flask_API_Environment.postman_environment.json`
3. Update the `base_url` variable if needed
4. Run the requests to test the API

## Configuration

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `FLASK_ENV` | Flask environment | `development` |
| `FLASK_DEBUG` | Debug mode | `True` |
| `SECRET_KEY` | Flask secret key | Generated |
| `PORT` | Server port | `5000` |

### Docker Configuration

- **Development**: Uses volume mounting for live code changes
- **Production**: Copies code into container, optimized for size and security

## Deployment

### Production Checklist

1. ✅ Set `FLASK_ENV=production`
2. ✅ Set `FLASK_DEBUG=False`
3. ✅ Use strong `SECRET_KEY`
4. ✅ Configure production database
5. ✅ Set up proper logging
6. ✅ Configure reverse proxy (nginx)
7. ✅ Set up SSL certificates
8. ✅ Configure monitoring and alerts

### Cloud Deployment

This template is ready for deployment to:

- **Google Cloud Run**
- **AWS ECS/Fargate**
- **Azure Container Instances**
- **Heroku**
- **DigitalOcean App Platform**

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Run tests and linting
5. Submit a pull request

## License

This project is licensed under the MIT License.

## Support

For questions or issues, please open an issue in the repository.

# Makefile for common development tasks

.PHONY: help install install-dev test lint format clean run dev prod docker-build docker-run setup

help: ## Show this help message
	@echo "Available commands:"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

install: ## Install production dependencies
	uv pip install -r requirements.txt

install-dev: ## Install development dependencies
	uv pip install -r requirements-dev.txt

test: ## Run tests
	pytest

test-cov: ## Run tests with coverage
	pytest --cov=app --cov-report=html --cov-report=term

lint: ## Run linting
	flake8 app tests
	mypy app

format: ## Format code
	black app tests
	isort app tests

format-check: ## Check code formatting
	black --check app tests
	isort --check-only app tests

clean: ## Clean up temporary files
	find . -type f -name "*.pyc" -delete
	find . -type d -name "__pycache__" -delete
	find . -type d -name "*.egg-info" -exec rm -rf {} +
	rm -rf build/
	rm -rf dist/
	rm -rf .pytest_cache/
	rm -rf htmlcov/
	rm -rf .coverage

run: ## Run the application
	python run.py

dev: ## Run development server with Docker
	docker-compose up --build

stg: ## Run staging server with Docker
	./switch_env.sh stg && docker-compose up --build

prd: ## Run production server with Docker
	./switch_env.sh prd && docker-compose up --build

switch-dev: ## Switch to development environment
	./switch_env.sh dev

switch-stg: ## Switch to staging environment
	./switch_env.sh stg

switch-prd: ## Switch to production environment
	./switch_env.sh prd

docker-build: ## Build Docker image
	docker build -f Dockerfile -t python-flask-api .

docker-build-dev: ## Build development Docker image
	docker build -f Dockerfile.dev -t python-flask-api-dev .

docker-run: ## Run Docker container
	docker run -p 5000:5000 --env-file .env python-flask-api

setup: ## Initial setup
	chmod +x setup.sh
	./setup.sh

pre-commit-install: ## Install pre-commit hooks
	pre-commit install

pre-commit-run: ## Run pre-commit on all files
	pre-commit run --all-files

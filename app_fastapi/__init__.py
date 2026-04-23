"""FastAPI application factory.

Alternative to app/ (Flask). Use this scaffold for async/high-throughput services.
Reference: ptp-crawl repo.

To activate:
1. Rename this directory to app/ (or update run_fastapi.py entrypoint)
2. Update requirements.txt: add fastapi, uvicorn[standard]; remove flask, gunicorn
3. Update Dockerfile CMD: uvicorn app_fastapi.main:app --host 0.0.0.0 --port 8080
"""

from app_fastapi.main import create_app  # noqa: F401

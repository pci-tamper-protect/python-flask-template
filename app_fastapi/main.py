"""FastAPI application factory and router."""

import os

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app_fastapi.routes import router


def create_app() -> FastAPI:
    load_dotenv()

    app = FastAPI(
        title=os.getenv("SERVICE_NAME", "ptp-service"),
        version="0.1.0",
        docs_url="/docs" if os.getenv("FLASK_ENV", "dev") != "prd" else None,
    )

    origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",")]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(router, prefix="/api")

    return app


app = create_app()

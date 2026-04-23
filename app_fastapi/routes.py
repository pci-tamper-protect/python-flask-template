"""FastAPI route definitions."""

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class HealthResponse(BaseModel):
    status: str
    message: str


class HelloResponse(BaseModel):
    message: str
    status: str


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    return HealthResponse(status="healthy", message="API is running")


@router.get("/hello", response_model=HelloResponse)
async def hello(name: str = "World") -> HelloResponse:
    return HelloResponse(message=f"Hello, {name}!", status="success")

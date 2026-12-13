"""FastAPI application entrypoint for WorkElate — Procurement Intelligence Assistant."""
from pathlib import Path
import sys

# Ensure Renewal/ root is importable when running `uvicorn backend.app.main:app`
_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.routes import create_router
from backend.app.core.config import DEFAULT_DATASET_SIZE
from backend.app.services.assistant_service import ConversationalAssistantService
from backend.app.services.workspace import RenewalWorkspaceService


def create_app(initial_size: str = DEFAULT_DATASET_SIZE) -> FastAPI:
    app = FastAPI(
        title="WorkElate — Procurement Intelligence Assistant",
        description="Evidence before decisions. Deterministic Renewal API backed by the verified core engine.",
        version="1.0.0",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "http://127.0.0.1:4173",
            "http://localhost:4173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    service = RenewalWorkspaceService(initial_size=initial_size)
    assistant = ConversationalAssistantService(service)
    app.state.service = service
    app.state.assistant = assistant
    app.include_router(create_router(service, assistant))
    return app


app = create_app()

"""
FastAPI app for the AI Customer Support Refund Agent.

Responsibilities:
- POST /chat     -> runs the refund agent
- GET /logs      -> returns saved reasoning logs
- GET /health    -> health check endpoint

The HTTP layer intentionally stays thin.
The actual AI orchestration lives inside agent.py.
"""

from __future__ import annotations

import json
import os
import traceback
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from uuid import uuid4
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

try:
    from agent import run_refund_agent
except (ModuleNotFoundError, ImportError):
    from backend.agent import run_refund_agent


# Environment setup
# ---------------------------------------------------------------------

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent

LOG_FILE = Path(
    os.getenv(
        "LOG_FILE",
        str(BASE_DIR / "logs" / "agent_logs.json"),
    )
)

LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

LOG_LOCK = Lock()


# ---------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------

app = FastAPI(
    title="AI Customer Support Agent",
    description="AI refund processing agent with policy enforcement.",
    version="1.0.0",
)

# Allow frontend communication
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------
# Request / Response Models
# ---------------------------------------------------------------------

class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    session_id: str = "default"
    conversation_history: list[dict[str, str]] = Field(default_factory=list)


class ChatResponse(BaseModel):
    request_id: str
    decision: str
    reason: str
    answer: str
    steps: list[dict] = []


class LogsResponse(BaseModel):
    logs: list[dict]


# ---------------------------------------------------------------------
# Startup validation
# ---------------------------------------------------------------------

@app.on_event("startup")
def startup_check() -> None:
    """
    Validate important environment configuration during startup.
    """

    has_openai = bool(os.getenv("OPENAI_API_KEY", "").strip())
    has_groq = bool(os.getenv("GROQ_API_KEY", "").strip())

    if not has_openai and not has_groq:
        print("WARNING: No LLM API key configured. The agent will run in fallback mode.")

    print("Refund agent backend started successfully.")


def _print_agent_trace(request_id: str, result: dict[str, Any]) -> None:
    """Print the agent result and reasoning steps to the terminal."""
    print(f"\n[refund-agent] request_id={request_id}")
    print(f"[refund-agent] decision={result.get('decision', '')}")
    print(f"[refund-agent] reason={result.get('reason', '')}")

    for index, step in enumerate(result.get("steps", []), start=1):
        print(f"[refund-agent] step {index}: {json.dumps(step, ensure_ascii=False)}")


# ---------------------------------------------------------------------
# Log helpers
# ---------------------------------------------------------------------

def _read_logs() -> list[dict]:
    """
    Read the JSON log file safely.
    """

    if not LOG_FILE.exists():
        return []

    try:
        with LOG_FILE.open("r", encoding="utf-8") as file:
            return json.load(file)

    except json.JSONDecodeError:
        # Prevent the app from crashing if the log file gets corrupted.
        return []


def _append_log(entry: dict) -> None:
    """
    Append one log entry safely using a thread lock.
    """

    with LOG_LOCK:
        logs = _read_logs()
        logs.append(entry)

        with LOG_FILE.open("w", encoding="utf-8") as file:
            json.dump(logs, file, indent=2)


def _build_log_entry(
    request_id: str,
    request: ChatRequest,
    timestamp: str,
    result: dict[str, Any] | None = None,
    *,
    status: str = "ok",
    error: str = "",
) -> dict[str, Any]:
    """Create a log record for both successful and failed requests."""
    result = result or {}
    return {
        "request_id": request_id,
        "session_id": request.session_id,
        "timestamp_utc": timestamp,
        "user_message": request.message.strip(),
        "status": status,
        "decision": result.get("decision", "ERROR" if status != "ok" else None),
        "reason": result.get("reason", error),
        "answer": result.get("answer", ""),
        "injection_flag": result.get("injection_flag", False),
        "injection_pattern": result.get("injection_pattern", ""),
        "error": error,
        "steps": result.get("steps", []),
    }


# ---------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------

@app.get("/health")
def health() -> dict:
    """
    Health check endpoint for Docker and monitoring.
    """

    return {
        "status": "ok",
        "service": "refund-agent-backend",
    }


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    """
    Run the refund agent on one customer message.
    """

    user_message = request.message.strip()

    if not user_message:
        request_id = str(uuid4())
        timestamp = datetime.now(timezone.utc).isoformat()
        _append_log(
            {
                "request_id": request_id,
                "session_id": request.session_id,
                "timestamp_utc": timestamp,
                "user_message": request.message,
                "status": "error",
                "decision": "ERROR",
                "reason": "Message cannot be empty.",
                "answer": "",
                "error": "Message cannot be empty.",
                "steps": [
                    {
                        "type": "validation_error",
                        "field": "message",
                        "issue": "Message cannot be empty.",
                    }
                ],
            }
        )
        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty.",
        )

    request_id = str(uuid4())

    timestamp = datetime.now(timezone.utc).isoformat()

    try:
        result = run_refund_agent(
            user_message,
            session_id=request.session_id,
            conversation_history=request.conversation_history,
        )

    except ValueError as exc:
        # Usually configuration errors (missing API keys, etc.)
        print(f"[main] Configuration error: {exc}")
        _append_log(
            _build_log_entry(
                request_id,
                request,
                timestamp,
                status="error",
                error=str(exc),
            )
        )
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        # Surface the full traceback so the real cause is never hidden.
        print(f"[main] Agent execution error: {exc}")
        traceback.print_exc()

        _append_log(
            _build_log_entry(
                request_id,
                request,
                timestamp,
                status="error",
                error=str(exc),
            )
        )

        raise HTTPException(
            status_code=500,
            detail=f"The refund agent failed to process the request: {exc}",
        ) from exc

    # Save reasoning trace
    log_entry = _build_log_entry(request_id, request, timestamp, result=result)

    _print_agent_trace(request_id, result)
    _append_log(log_entry)

    return ChatResponse(
        request_id=request_id,
        decision=result.get("decision", "ESCALATED"),
        reason=result.get("reason", "Unknown error."),
        answer=result.get("answer", ""),
        steps=result.get("steps", []),
    )


@app.get("/logs", response_model=LogsResponse)
def logs(limit: int = 20) -> LogsResponse:
    """
    Return the newest saved reasoning logs.
    """

    limit = max(limit, 1)

    all_logs = _read_logs()

    latest_logs = list(reversed(all_logs))[:limit]

    return LogsResponse(logs=latest_logs)

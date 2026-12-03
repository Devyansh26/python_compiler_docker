"""
main.py — FastAPI app exposing:

  POST /execute          → run code, return result (short jobs, <3s)
  WS   /ws/execute       → run code, stream output in real-time
  GET  /health           → liveness probe
"""

import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

from app.challenges import build_judge_script, get_platform_payload
from app.executor import DockerExecutor, ExecutionResult, SUPPORTED_LANGUAGES
from app.rate_limiter import RateLimiter

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

MAX_CODE_LENGTH  = 50_000   # characters
MAX_INPUT_LENGTH = 10_000
MAX_WORKERS      = 10       # concurrent Docker containers
RATE_LIMIT_RPM   = 20       # requests per minute per IP

# ---------------------------------------------------------------------------
# Lifespan: build thread pool once at startup
# ---------------------------------------------------------------------------

executor: DockerExecutor
thread_pool: ThreadPoolExecutor
rate_limiter: RateLimiter


@asynccontextmanager
async def lifespan(app: FastAPI):
    global executor, thread_pool, rate_limiter
    executor     = DockerExecutor()
    thread_pool  = ThreadPoolExecutor(max_workers=MAX_WORKERS)
    rate_limiter = RateLimiter(max_rpm=RATE_LIMIT_RPM)
    yield
    thread_pool.shutdown(wait=False)


app = FastAPI(
    title="Python Code Executor",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # tighten this in production
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class ExecuteRequest(BaseModel):
    code: str = Field(..., description="Source code to execute")
    stdin: Optional[str] = Field("", description="Input to pass via stdin")
    language: str = Field(
        "python", description="Programming language (python, cpp, java)"
    )

    @field_validator("language")
    @classmethod
    def validate_language(cls, v: str) -> str:
        if v not in SUPPORTED_LANGUAGES:
            raise ValueError(f"Unsupported language: {v}. Supported: {SUPPORTED_LANGUAGES}")
        return v

    @field_validator("code")
    @classmethod
    def validate_code(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("code cannot be empty")
        if len(v) > MAX_CODE_LENGTH:
            raise ValueError(f"code exceeds {MAX_CODE_LENGTH} character limit")
        return v

    @field_validator("stdin")
    @classmethod
    def validate_stdin(cls, v: str) -> str:
        if v and len(v) > MAX_INPUT_LENGTH:
            raise ValueError(f"stdin exceeds {MAX_INPUT_LENGTH} character limit")
        return v or ""


class ExecuteResponse(BaseModel):
    stdout: str
    stderr: str
    exit_code: int
    duration_ms: int
    error: str = ""


class SubmitRequest(BaseModel):
    challenge_id: str = Field(..., description="Challenge identifier")
    code: str = Field(..., description="Learner solution code")


class ChallengeResult(BaseModel):
    challenge_id: str
    passed: bool
    failed_case: Optional[str] = None
    message: str = ""
    passed_count: int = 0
    failed_count: int = 0
    total_count: int = 0
    cases: list[dict] = Field(default_factory=list)


class PlatformResponse(BaseModel):
    topic: dict
    lessons: list[dict]
    challenges: list[dict]


# ---------------------------------------------------------------------------
# Helper: run executor in thread pool (non-blocking)
# ---------------------------------------------------------------------------


async def run_in_thread(code: str, stdin: str, language: str = "python") -> ExecutionResult:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        thread_pool,
        executor.run,
        code,
        stdin,
        language,
    )


async def run_judge_in_thread(challenge_id: str, code: str) -> ExecutionResult:
    script = build_judge_script(challenge_id, code)
    return await run_in_thread(script, "")


# ---------------------------------------------------------------------------
# REST endpoint  POST /execute
# ---------------------------------------------------------------------------


@app.post("/execute", response_model=ExecuteResponse)
async def execute(req: ExecuteRequest, client_ip: str = "unknown"):
    # Rate limit
    if not rate_limiter.allow(client_ip):
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded. Max 20 requests per minute.",
        )

    result = await run_in_thread(req.code, req.stdin or "", req.language)

    return ExecuteResponse(
        stdout=result.stdout,
        stderr=result.stderr,
        exit_code=result.exit_code,
        duration_ms=result.duration_ms,
        error=result.error,
    )

# ---------------------------------------------------------------------------
# WebSocket  WS /ws/execute
# Sends JSON frames so the frontend can update the UI incrementally.
#
# Protocol (client → server):  { "code": "...", "stdin": "..." }
# Protocol (server → client):
#   { "type": "running" }
#   { "type": "stdout",   "data": "..." }
#   { "type": "stderr",   "data": "..." }
#   { "type": "done",     "exit_code": 0, "duration_ms": 123 }
#   { "type": "error",    "message": "..." }
# ---------------------------------------------------------------------------


# @app.websocket("/ws/execute")
# async def ws_execute(websocket: WebSocket):
#     await websocket.accept()
#     try:
#         raw = await asyncio.wait_for(websocket.receive_text(), timeout=30)
#         data = json.loads(raw)
#     except asyncio.TimeoutError:
#         await websocket.send_json({"type": "error", "message": "No message received in 30s"})
#         await websocket.close()
#         return
#     except Exception as e:
#         await websocket.send_json({"type": "error", "message": f"Invalid message: {e}"})
#         await websocket.close()
#         return

#     code  = data.get("code", "").strip()
#     stdin = data.get("stdin", "")
#     language = data.get("language", "python")

#     if not code:
#         await websocket.send_json({"type": "error", "message": "code is required"})
#         await websocket.close()
#         return

#     if len(code) > MAX_CODE_LENGTH:
#         await websocket.send_json({"type": "error", "message": "code too long"})
#         await websocket.close()
#         return

#     await websocket.send_json({"type": "running"})

#     try:
#         result = await run_in_thread(code, stdin, language)
#     except Exception as e:
#         await websocket.send_json({"type": "error", "message": str(e)})
#         await websocket.close()
#         return

#     if result.error:
#         await websocket.send_json({"type": "error", "message": result.error})
#     else:
#         if result.stdout:
#             await websocket.send_json({"type": "stdout", "data": result.stdout})
#         if result.stderr:
#             await websocket.send_json({"type": "stderr", "data": result.stderr})

#     await websocket.send_json({
#         "type":        "done",
#         "exit_code":   result.exit_code,
#         "duration_ms": result.duration_ms,
#     })
#     await websocket.close()


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------


@app.get("/health")
async def health():
    return {"status": "ok", "workers": MAX_WORKERS}

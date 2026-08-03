"""Hermes Live Gateway - Main FastAPI Application"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import sys
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional, Set

from fastapi import (
    FastAPI, WebSocket, WebSocketDisconnect, HTTPException,
    Depends, Header
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
import uvicorn

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Add hermes-live to path so adapter/voice import works
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Voice support
from voice.session import VoiceManager, VoiceState

# Add hermes-live to path so adapter/voice import works


# ============================================================
# Configuration
# ============================================================

DEFAULT_HOST = os.getenv("HERMES_LIVE_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.getenv("HERMES_LIVE_PORT", "8643"))
API_TOKEN = os.getenv("HERMES_LIVE_TOKEN", "")  # Empty = no auth

# ============================================================
# Event Types
# ============================================================

class EventType:
    TASK_CREATED = "task.created"
    TASK_STARTED = "task.started"
    TASK_COMPLETED = "task.completed"
    TASK_FAILED = "task.failed"
    TASK_CANCELLED = "task.cancelled"
    TASK_STOPPED = "task.stopped"

    AGENT_STARTED = "agent.started"
    AGENT_COMPLETED = "agent.completed"
    AGENT_SPAWNED = "agent.spawned"

    TOOL_STARTED = "tool.started"
    TOOL_COMPLETED = "tool.completed"
    TOOL_FAILED = "tool.failed"

    MESSAGE_USER = "message.user"
    MESSAGE_HERMES = "message.hermes"
    MESSAGE_DELTA = "message.delta"

    VOICE_LISTENING = "voice.listening"
    VOICE_TRANSCRIBING = "voice.transcribing"
    VOICE_SPEAKING = "voice.speaking"

    SYSTEM_CONNECTED = "system.connected"
    SYSTEM_DISCONNECTED = "system.disconnected"


# ============================================================
# Models
# ============================================================

class TaskCreateRequest(BaseModel):
    prompt: str
    session_id: Optional[str] = None
    system_prompt: Optional[str] = None
    model: Optional[str] = None
    tools: Optional[List[str]] = None
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict)


class TaskCreateResponse(BaseModel):
    task_id: str
    status: str = "created"
    created_at: float


class TaskStatusResponse(BaseModel):
    task_id: str
    status: str
    created_at: float
    started_at: Optional[float] = None
    completed_at: Optional[float] = None
    session_id: Optional[str] = None
    error: Optional[str] = None


class Event(BaseModel):
    type: str
    task_id: Optional[str] = None
    timestamp: float = Field(default_factory=time.time)
    payload: Dict[str, Any] = Field(default_factory=dict)


class WebSocketMessage(BaseModel):
    type: str
    payload: Dict[str, Any] = Field(default_factory=dict)


# ============================================================
# In-Memory State
# ============================================================

class TaskState:
    def __init__(self, task_id: str, request: TaskCreateRequest):
        self.task_id = task_id
        self.request = request
        self.status = "created"
        self.created_at = time.time()
        self.started_at: Optional[float] = None
        self.completed_at: Optional[float] = None
        self.session_id: Optional[str] = None
        self.error: Optional[str] = None
        self.agent_task: Optional[asyncio.Task] = None
        self.accumulated_response = ""

    def to_status(self) -> TaskStatusResponse:
        return TaskStatusResponse(
            task_id=self.task_id,
            status=self.status,
            created_at=self.created_at,
            started_at=self.started_at,
            completed_at=self.completed_at,
            session_id=self.session_id,
            error=self.error,
        )


# Global state
tasks: Dict[str, TaskState] = {}
ws_connections: Set[WebSocket] = set()
hermes_adapter = None
voice_manager = None


# ============================================================
# Auth Dependency
# ============================================================

async def verify_token(authorization: Optional[str] = Header(None)):
    if not API_TOKEN:
        return
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
    if authorization[7:] != API_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid token")


# ============================================================
# WebSocket Manager
# ============================================================

async def broadcast_ws(message: WebSocketMessage):
    dead = set()
    for ws in ws_connections:
        try:
            await ws.send_json(message.model_dump())
        except Exception:
            dead.add(ws)
    for ws in dead:
        ws_connections.discard(ws)


async def emit_event(event: Event):
    logger.info(f"Event: {event.type} task={event.task_id}")
    await broadcast_ws(WebSocketMessage(type=event.type, payload={
        "task_id": event.task_id,
        "timestamp": event.timestamp,
        **event.payload
    }))


# ============================================================
# Task Execution (direct Hermes adapter)
# ============================================================

async def run_task_direct(task: TaskState):
    """Execute a task via the Hermes AIAgent adapter (no API server needed)."""
    global hermes_adapter

    try:
        task.status = "running"
        task.started_at = time.time()
        task.session_id = task.request.session_id or task.task_id

        await emit_event(Event(
            type=EventType.TASK_STARTED,
            task_id=task.task_id,
            payload={"prompt": task.request.prompt[:200]}
        ))

        # Streaming callbacks
        loop = asyncio.get_event_loop()

        def _text_cb(delta: Optional[str]):
            if delta is None:
                return
            task.accumulated_response += delta
            asyncio.run_coroutine_threadsafe(
                emit_event(Event(
                    type=EventType.MESSAGE_DELTA,
                    task_id=task.task_id,
                    payload={"delta": delta}
                )),
                loop
            )

        def _tool_cb(event_type: str, tool_name: str = None, preview: str = None, args=None, **kwargs):
            if event_type == "tool.started":
                asyncio.run_coroutine_threadsafe(
                    emit_event(Event(
                        type=EventType.TOOL_STARTED,
                        task_id=task.task_id,
                        payload={"tool": tool_name, "preview": preview}
                    )),
                    loop
                )
            elif event_type == "tool.completed":
                is_error = kwargs.get("is_error", False)
                # Hermes emits "tool.completed" with is_error=True (no separate "tool.failed")
                # Map to our event types: tool.failed if error, else tool.completed
                event_type_out = EventType.TOOL_FAILED if is_error else EventType.TOOL_COMPLETED
                asyncio.run_coroutine_threadsafe(
                    emit_event(Event(
                        type=event_type_out,
                        task_id=task.task_id,
                        payload={
                            "tool": tool_name,
                            "duration": kwargs.get("duration", 0),
                            "error": is_error,
                        }
                    )),
                    loop
                )

        # Run in executor (AIAgent is sync)
        result = await loop.run_in_executor(
            None,
            lambda: hermes_adapter.run_task_sync(
                session_id=task.session_id,
                user_message=task.request.prompt,
                system_prompt=task.request.system_prompt,
                model=task.request.model,
                stream_delta_callback=_text_cb,
                tool_progress_callback=_tool_cb,
            )
        )

        task.status = "completed"
        task.completed_at = time.time()
        final = result.get("final_response", "") if isinstance(result, dict) else str(result)
        await emit_event(Event(
            type=EventType.TASK_COMPLETED,
            task_id=task.task_id,
            payload={
                "response": final[:500],
                "full_response": final or task.accumulated_response,
            }
        ))

    except Exception as e:
        logger.exception(f"Task {task.task_id} failed: {e}")
        task.status = "failed"
        task.completed_at = time.time()
        task.error = str(e)
        await emit_event(Event(
            type=EventType.TASK_FAILED,
            task_id=task.task_id,
            payload={"error": str(e)}
        ))


# ============================================================
# FastAPI App
# ============================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    global hermes_adapter, voice_manager
    from adapter.hermes_agent import HermesAgentAdapter
    try:
        hermes_adapter = HermesAgentAdapter()

        # Voice event emitter wraps dict into Event for emit_event compatibility
        async def voice_event_emitter(event_dict: Dict[str, Any]):
            await emit_event(Event(
                type=event_dict.get("type", "voice.unknown"),
                task_id=event_dict.get("task_id"),
                timestamp=event_dict.get("timestamp", time.time()),
                payload=event_dict.get("payload", {}),
            ))

        voice_manager = VoiceManager(hermes_adapter, voice_event_emitter)
        # Inject MVP-2 task machinery so voice-spawned tasks share the same stream
        voice_manager.bind_task_infra(tasks, TaskState, TaskCreateRequest, run_task_direct)
        logger.info(f"Hermes Live Gateway starting on {DEFAULT_HOST}:{DEFAULT_PORT}")
        logger.info(f"Voice: STT={voice_manager.stt.name} TTS={voice_manager.tts.name}")
        await emit_event(Event(type=EventType.SYSTEM_CONNECTED, payload={}))
    except Exception as e:
        logger.error(f"Failed to init: {e}")
    yield
    if voice_manager:
        await voice_manager.shutdown()
    await emit_event(Event(type=EventType.SYSTEM_DISCONNECTED, payload={}))


app = FastAPI(title="Hermes Live Gateway", version="0.1.0", lifespan=lifespan)

# CORS: restricted to configured origins (never "*" in production/Cloudflare-exposed).
# Dev override via HERMES_LIVE_CORS_ORIGINS (comma-separated). Default: localhost only.
_CORS_RAW = os.getenv("HERMES_LIVE_CORS_ORIGINS", "http://127.0.0.1:8080,http://localhost:8080")
_ALLOWED_ORIGINS = [o.strip() for o in _CORS_RAW.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "hermes-live",
        "version": "0.1.0",
        "hermes_adapter": hermes_adapter is not None,
    }


@app.post("/api/v1/tasks", response_model=TaskCreateResponse, dependencies=[Depends(verify_token)])
async def create_task(request: TaskCreateRequest):
    if hermes_adapter is None:
        raise HTTPException(status_code=503, detail="Hermes adapter not ready")
    task_id = f"task_{uuid.uuid4().hex[:12]}"
    task = TaskState(task_id, request)
    tasks[task_id] = task

    await emit_event(Event(
        type=EventType.TASK_CREATED,
        task_id=task_id,
        payload={"prompt": request.prompt[:200]}
    ))

    task.agent_task = asyncio.create_task(run_task_direct(task))
    return TaskCreateResponse(task_id=task_id, status=task.status, created_at=task.created_at)


@app.get("/api/v1/tasks", dependencies=[Depends(verify_token)])
async def list_tasks():
    return [t.to_status() for t in tasks.values()]


@app.get("/api/v1/tasks/{task_id}", response_model=TaskStatusResponse, dependencies=[Depends(verify_token)])
async def get_task(task_id: str):
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="Task not found")
    return tasks[task_id].to_status()


@app.post("/api/v1/tasks/{task_id}/stop", dependencies=[Depends(verify_token)])
async def stop_task(task_id: str):
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="Task not found")
    task = tasks[task_id]
    if task.agent_task and not task.agent_task.done():
        task.agent_task.cancel()
    task.status = "cancelled"
    task.completed_at = time.time()
    await emit_event(Event(type=EventType.TASK_STOPPED, task_id=task_id, payload={}))
    return {"status": "stopped"}


@app.websocket("/api/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    ws_connections.add(websocket)
    await websocket.send_json(WebSocketMessage(
        type="welcome",
        payload={"message": "Connected to Hermes Live Gateway", "adapter": hermes_adapter is not None}
    ).model_dump())

    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")
            if msg_type == "ping":
                await websocket.send_json(WebSocketMessage(type="pong", payload={}).model_dump())
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.warning(f"WebSocket error: {e}")
    finally:
        ws_connections.discard(websocket)


# ============================================================
# Voice Endpoints
# ============================================================

class VoiceSessionRequest(BaseModel):
    session_id: Optional[str] = None


class VoiceAudioRequest(BaseModel):
    session_id: str
    audio: str  # base64-encoded audio
    mime_type: str = "audio/webm"
    text: Optional[str] = None  # for STT injection (testing)


@app.post("/api/v1/voice/session", dependencies=[Depends(verify_token)])
async def create_voice_session(req: VoiceSessionRequest):
    if voice_manager is None:
        raise HTTPException(status_code=503, detail="Voice not ready")
    sess = voice_manager.create_session(req.session_id)
    await emit_event(Event(type="voice.session.created", payload={"session_id": sess.session_id}))
    return {"session_id": sess.session_id, "state": sess.state,
            "stt": voice_manager.stt.name, "tts": voice_manager.tts.name}


@app.get("/api/v1/voice/status", dependencies=[Depends(verify_token)])
async def voice_status():
    """Return STT/TTS provider status (no secrets)."""
    from voice.providers import stt_provider_status
    import os
    return {
        "stt": stt_provider_status(),
        "tts": {"type": voice_manager.tts.name if voice_manager else "unknown"},
        "hermes_model": os.getenv("HERMES_LIVE_MODEL", "default (config)"),
        "hermes_provider": os.getenv("HERMES_LIVE_PROVIDER", "default (config)"),
    }


@app.get("/api/v1/voice/session/{session_id}", dependencies=[Depends(verify_token)])
async def get_voice_session(session_id: str):
    sess = voice_manager.get_session(session_id) if voice_manager else None
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    return sess.get_state()


@app.post("/api/v1/voice/{session_id}/listen", dependencies=[Depends(verify_token)])
async def voice_start_listening(session_id: str):
    """Signal: user started speaking (barge-in if currently speaking)."""
    sess = voice_manager.get_session(session_id) if voice_manager else None
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    await sess.start_listening()
    return {"state": sess.state}


@app.post("/api/v1/voice/{session_id}/audio", dependencies=[Depends(verify_token)])
async def voice_process_audio(req: VoiceAudioRequest):
    """Process audio: STT -> Hermes -> TTS -> emit voice.audio event."""
    sess = voice_manager.get_session(req.session_id) if voice_manager else None
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")

    # Optionally inject STT text (testing without real audio)
    if req.text:
        voice_manager.inject_stt_text(req.session_id, req.text)
        audio_data = b""
        mime = "text/plain"
    else:
        audio_data = base64.b64decode(req.audio)
        mime = req.mime_type

    # Run pipeline in background (don't block HTTP)
    asyncio.create_task(sess.process_audio(audio_data, mime))
    return {"accepted": True, "state": sess.state}


@app.post("/api/v1/voice/{session_id}/stop", dependencies=[Depends(verify_token)])
async def voice_stop(session_id: str):
    sess = voice_manager.get_session(session_id) if voice_manager else None
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    await sess.stop()
    return {"state": sess.state}


@app.post("/api/v1/voice/{session_id}/interrupt", dependencies=[Depends(verify_token)])
async def voice_interrupt(session_id: str):
    """Barge-in: interrupt current speech."""
    sess = voice_manager.get_session(session_id) if voice_manager else None
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    sess.interrupt()
    return {"state": sess.state}


def _is_loopback(host: str) -> bool:
    """Loopback hosts allowed without token (local dev)."""
    h = host.strip().lower()
    return h in ("127.0.0.1", "localhost", "::1", "ip6-localhost", "[::1]")


def _enforce_bind_auth(host: str, token: str):
    """Refuse to bind external/non-loopback interface without HERMES_LIVE_TOKEN.
    Loopback (127.0.0.1/localhost/::1) is allowed without token for dev.
    0.0.0.0 / external IP / non-loopback without token → startup fails.
    Token is never printed/logged.
    """
    if not token and not _is_loopback(host):
        # Refuse external bind without auth. Do NOT echo token or host details beyond interface type.
        raise SystemExit(
            "Refusing to bind to non-loopback interface without HERMES_LIVE_TOKEN. "
            "Set HERMES_LIVE_TOKEN, or bind to 127.0.0.1/localhost for local development."
        )


def main():
    _enforce_bind_auth(DEFAULT_HOST, API_TOKEN)
    uvicorn.run("gateway.main:app", host=DEFAULT_HOST, port=DEFAULT_PORT, reload=False, log_level="info")


if __name__ == "__main__":
    main()
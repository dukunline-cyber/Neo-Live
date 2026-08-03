"""
Voice Session Manager — orchestrates the voice interaction loop.

State machine: idle → listening → transcribing → thinking → speaking
Barge-in: if user interrupts during speaking, stop TTS playback, return to listening.

Uses the SAME HermesAgentAdapter as MVP-2 (no separate Hermes instance).
"""
from __future__ import annotations
import asyncio
import base64
import json
import logging
import time
import uuid
from typing import Any, Callable, Dict, Optional

from voice.providers import STTProvider, TTSProvider, create_stt_provider, create_tts_provider

logger = logging.getLogger(__name__)


class VoiceState:
    IDLE = "idle"
    LISTENING = "listening"
    TRANSCRIBING = "transcribing"
    THINKING = "thinking"
    SPEAKING = "speaking"


class VoiceSession:
    """A single voice conversation session."""

    def __init__(
        self,
        session_id: str,
        hermes_adapter,
        stt: STTProvider,
        tts: TTSProvider,
        event_emitter: Callable,
        task_infra: Optional[tuple] = None,
        session_label: str = "voice",
    ):
        self.session_id = session_id
        self.hermes = hermes_adapter
        self.stt = stt
        self.tts = tts
        self.emit = event_emitter
        self.label = session_label
        self._task_infra = task_infra

        self.state = VoiceState.IDLE
        self.history: list[Dict[str, str]] = []  # conversation continuity
        self._interrupt_event = asyncio.Event()
        self._speaking_task: Optional[asyncio.Task] = None
        self._lock = asyncio.Lock()
        self.created_at = time.time()

    async def _set_state(self, state: str):
        self.state = state
        await self.emit({
            "type": f"voice.{state}",
            "task_id": None,
            "timestamp": time.time(),
            "payload": {
                "session_id": self.session_id,
                "state": state,
                "timestamp": time.time(),
            }
        })

    async def start_listening(self):
        """Transition to listening state."""
        async with self._lock:
            if self.state == VoiceState.SPEAKING:
                # Barge-in: stop current speech
                await self._stop_speaking()
            await self._set_state(VoiceState.LISTENING)

    async def _stop_speaking(self):
        """Stop TTS playback (barge-in)."""
        if self._speaking_task and not self._speaking_task.done():
            self._speaking_task.cancel()
            try:
                await self._speaking_task
            except asyncio.CancelledError:
                pass
        self._speaking_task = None

    async def process_audio(self, audio_data: bytes, mime_type: str = "audio/webm"):
        """Full pipeline: audio → STT → Hermes → TTS → audio out."""
        async with self._lock:
            if self.state == VoiceState.SPEAKING:
                # Barge-in mid-speech
                await self._stop_speaking()

            # Transcribing
            await self._set_state(VoiceState.TRANSCRIBING)
            try:
                transcript = await self.stt.transcribe(audio_data, mime_type)
            except Exception as e:
                logger.error(f"STT failed: {e}")
                await self.emit({
                    "type": "voice.error",
                    "payload": {"session_id": self.session_id, "phase": "stt", "error": str(e)}
                })
                await self._set_state(VoiceState.LISTENING)
                return

            if not transcript or not transcript.strip():
                await self._set_state(VoiceState.LISTENING)
                return

            # User message event
            await self.emit({
                "type": "message.user",
                "payload": {
                    "session_id": self.session_id,
                    "text": transcript,
                    "channel": "voice",
                }
            })
            self.history.append({"role": "user", "content": transcript})

            # Task intent detection: if user explicitly asks to run/execute/task,
            # spawn a real task via the SAME adapter (appears in dashboard stream)
            if self._is_task_intent(transcript):
                await self._spawn_task(transcript)
                # Still give verbal ack
                ack = f"Starting task: {transcript[:60]}"
                await self.emit({
                    "type": "message.hermes",
                    "payload": {"session_id": self.session_id, "text": ack, "channel": "voice"}
                })
                self.history.append({"role": "assistant", "content": ack})
                await self._set_state(VoiceState.SPEAKING)
                await self._synthesize_and_emit(ack)
                await self._wait_playback()
                await self._set_state(VoiceState.LISTENING)
                return

            # Thinking
            await self._set_state(VoiceState.THINKING)
            try:
                response = await self._query_hermes(transcript)
            except Exception as e:
                logger.error(f"Hermes query failed: {e}")
                await self.emit({
                    "type": "voice.error",
                    "payload": {"session_id": self.session_id, "phase": "hermes", "error": str(e)}
                })
                await self._set_state(VoiceState.LISTENING)
                return

            if not response:
                await self._set_state(VoiceState.LISTENING)
                return

            self.history.append({"role": "assistant", "content": response})

            # Hermes message event
            await self.emit({
                "type": "message.hermes",
                "payload": {
                    "session_id": self.session_id,
                    "text": response,
                    "channel": "voice",
                }
            })

            # Speaking
            await self._set_state(VoiceState.SPEAKING)
            audio_out = await self._synthesize_and_emit(response)
            if audio_out:
                # Keep speaking state until playback done or interrupted
                # (browser handles actual playback; we wait for client ack or timeout)
                await self._wait_playback()

            # Back to listening
            await self._set_state(VoiceState.LISTENING)

    async def _query_hermes(self, text: str) -> str:
        """Query Hermes with conversation continuity.

        Uses the SAME adapter as MVP-2 — so if the user asks to run a task,
        the adapter emits task.* events into the same stream (dashboard sees it).
        """
        # Build context from history (last N turns)
        context = "\n".join(f"{m['role']}: {m['content']}" for m in self.history[-10:])

        result = await asyncio.get_running_loop().run_in_executor(
            None,
            lambda: self.hermes.run_task_sync(
                session_id=f"voice-{self.session_id}",
                user_message=text,
                system_prompt=(
                    "You are Hermes in a voice conversation. Be concise (1-3 sentences). "
                    "If the user asks to perform a task, run a command, or execute something, "
                    "DO IT using your tools — the task will appear in their live dashboard. "
                    "After completing, give a brief spoken summary.\n\n"
                    f"Conversation so far:\n{context}"
                ),
            )
        )
        if isinstance(result, dict):
            return result.get("final_response", "")
        return str(result)

    def _is_task_intent(self, text: str) -> bool:
        """Detect explicit task/command intent in transcript."""
        t = text.lower()
        keywords = ["run", "execute", "task", "command", "create task", "start task",
                    "do a task", "perform", "spawn", "launch", "terminal command"]
        return any(k in t for k in keywords)

    async def _spawn_task(self, text: str):
        """Spawn a real task via the SAME Hermes adapter (MVP-2 path)."""
        if not self._task_infra:
            logger.warning("Task infra not bound — skipping task spawn")
            return
        tasks, TaskState, TaskCreateRequest, run_task_direct = self._task_infra
        import uuid
        task_id = f"task_{uuid.uuid4().hex[:12]}"
        req = TaskCreateRequest(prompt=text, session_id=f"voice-{self.session_id}")
        task = TaskState(task_id, req)
        tasks[task_id] = task
        await self.emit({
            "type": "task.created",
            "task_id": task_id,
            "timestamp": time.time(),
            "payload": {"prompt": text[:200], "source": "voice"}
        })
        task.agent_task = asyncio.create_task(run_task_direct(task))
        logger.info(f"Voice spawned task {task_id}")

    async def _synthesize_and_emit(self, text: str) -> Optional[bytes]:
        """Synthesize TTS and emit audio event to client."""
        try:
            audio = await self.tts.synthesize(text)
            audio_b64 = base64.b64encode(audio).decode()
            await self.emit({
                "type": "voice.audio",
                "payload": {
                    "session_id": self.session_id,
                    "audio": audio_b64,
                    "mime": "audio/mpeg",
                    "text": text,
                }
            })
            return audio
        except Exception as e:
            logger.error(f"TTS failed: {e}")
            await self.emit({
                "type": "voice.error",
                "payload": {"session_id": self.session_id, "phase": "tts", "error": str(e)}
            })
            return None

    async def _wait_playback(self):
        """Wait for client to acknowledge playback end, or barge-in."""
        # Simple: wait on interrupt event with timeout (browser sends stop or next audio)
        try:
            await asyncio.wait_for(self._interrupt_event.wait(), timeout=30.0)
            self._interrupt_event.clear()
        except asyncio.TimeoutError:
            pass  # Normal completion

    async def stop(self):
        """User pressed stop — cancel everything, return to idle."""
        async with self._lock:
            await self._stop_speaking()
            self._interrupt_event.set()
            await self._set_state(VoiceState.IDLE)

    def interrupt(self):
        """Barge-in signal from client."""
        self._interrupt_event.set()

    def get_state(self) -> Dict[str, Any]:
        return {
            "session_id": self.session_id,
            "state": self.state,
            "history_len": len(self.history),
            "created_at": self.created_at,
        }


class VoiceManager:
    """Manages multiple voice sessions."""

    def __init__(self, hermes_adapter, event_emitter: Callable):
        self.hermes = hermes_adapter
        self.emit = event_emitter
        self.stt = create_stt_provider()
        self.tts = create_tts_provider()
        self.sessions: Dict[str, VoiceSession] = {}
        self._task_infra = None
        logger.info(f"VoiceManager init: STT={self.stt.name}, TTS={self.tts.name}")

    def bind_task_infra(self, tasks_dict, task_state_cls, task_req_cls, run_task_fn):
        """Bind MVP-2 task infrastructure so voice tasks share the same stream."""
        self._task_infra = (tasks_dict, task_state_cls, task_req_cls, run_task_fn)

    def create_session(self, session_id: Optional[str] = None) -> VoiceSession:
        sid = session_id or f"voice_{uuid.uuid4().hex[:8]}"
        if sid in self.sessions:
            return self.sessions[sid]
        sess = VoiceSession(sid, self.hermes, self.stt, self.tts, self.emit, self._task_infra)
        self.sessions[sid] = sess
        return sess

    def get_session(self, session_id: str) -> Optional[VoiceSession]:
        return self.sessions.get(session_id)

    def inject_stt_text(self, session_id: str, text: str):
        """Inject STT text (for testing without real audio)."""
        sess = self.sessions.get(session_id)
        if sess and isinstance(self.stt, object):
            # Only works if mock provider
            if hasattr(self.stt, "inject_text"):
                self.stt.inject_text(text)

    async def shutdown(self):
        for sess in self.sessions.values():
            await sess.stop()

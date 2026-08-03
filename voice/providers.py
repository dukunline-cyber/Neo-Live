"""
Voice Provider Abstractions for Hermes Live.

STTProvider: speech-to-text
TTSProvider: text-to-speech

Both are provider-agnostic interfaces. Concrete implementations:
- EdgeTTSProvider (cloud, free, no key)
- OpenAISTTProvider (OpenAI-compatible Whisper API)
- MockSTTProvider (for testing without API key)
"""
from __future__ import annotations
import abc
import asyncio
import io
import logging
import os
import time
from typing import AsyncGenerator, Optional

logger = logging.getLogger(__name__)


class STTProvider(abc.ABC):
    """Speech-to-text provider interface."""

    @abc.abstractmethod
    async def transcribe(self, audio_data: bytes, mime_type: str = "audio/webm") -> str:
        """Transcribe audio bytes to text. Returns transcript string."""
        raise NotImplementedError

    @property
    @abc.abstractmethod
    def name(self) -> str:
        raise NotImplementedError

    @property
    def supports_streaming(self) -> bool:
        return False


class TTSProvider(abc.ABC):
    """Text-to-speech provider interface."""

    @abc.abstractmethod
    async def synthesize(self, text: str, voice: Optional[str] = None) -> bytes:
        """Synthesize text to audio. Returns audio bytes (mp3)."""
        raise NotImplementedError

    @property
    @abc.abstractmethod
    def name(self) -> str:
        raise NotImplementedError

    @property
    def supports_streaming(self) -> bool:
        return False


# ============================================================
# Edge TTS (cloud, free, no API key)
# ============================================================

class EdgeTTSProvider(TTSProvider):
    def __init__(self, voice: str = "en-US-AriaNeural"):
        self._voice = voice
        try:
            import edge_tts
            self._edge_tts = edge_tts
        except ImportError:
            raise RuntimeError("edge_tts not installed. Run: pip install edge-tts")

    @property
    def name(self) -> str:
        return "edge-tts"

    async def synthesize(self, text: str, voice: Optional[str] = None) -> bytes:
        import tempfile
        import os
        voice = voice or self._voice
        tmp = tempfile.mktemp(suffix=".mp3")
        try:
            communicate = self._edge_tts.Communicate(text, voice)
            await communicate.save(tmp)
            with open(tmp, "rb") as f:
                return f.read()
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)


# ============================================================
# OpenAI-compatible STT (Whisper API)
# ============================================================

class OpenAISTTProvider(STTProvider):
    def __init__(self, api_key: str, base_url: str = "https://api.openai.com/v1", model: str = "whisper-1"):
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._model = model
        try:
            from openai import AsyncOpenAI
            self._client = AsyncOpenAI(api_key=api_key, base_url=self._base_url)
        except ImportError:
            raise RuntimeError("openai not installed")

    @property
    def name(self) -> str:
        return "openai-compatible"

    async def transcribe(self, audio_data: bytes, mime_type: str = "audio/webm") -> str:
        import tempfile
        import os
        # Determine extension from mime
        ext = "webm"
        if "wav" in mime_type:
            ext = "wav"
        elif "mp3" in mime_type:
            ext = "mp3"
        elif "ogg" in mime_type or "opus" in mime_type:
            ext = "ogg"
        elif "m4a" in mime_type:
            ext = "m4a"
        elif "flac" in mime_type:
            ext = "flac"

        tmp = tempfile.mktemp(suffix=f".{ext}")
        try:
            with open(tmp, "wb") as f:
                f.write(audio_data)
            with open(tmp, "rb") as f:
                result = await self._client.audio.transcriptions.create(
                    model=self._model,
                    file=(tmp, f.read()),
                )
            return result.text
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)


# ============================================================
# Mock STT (testing only — no API key needed)
# ============================================================

class MockSTTProvider(STTProvider):
    """Fallback for testing when no cloud STT key is available.
    Echoes a predetermined phrase or accepts text injection via API.
    """

    def __init__(self):
        self._pending_text: Optional[str] = None

    @property
    def name(self) -> str:
        return "mock"

    def inject_text(self, text: str):
        """Inject transcript (for browser text-mode testing)."""
        self._pending_text = text

    async def transcribe(self, audio_data: bytes, mime_type: str = "audio/webm") -> str:
        if self._pending_text:
            text = self._pending_text
            self._pending_text = None
            return text
        # Default echo for automated tests
        return "Hello Hermes, this is a voice test."


# ============================================================
# Provider Factory
# ============================================================

def create_stt_provider() -> STTProvider:
    """Create STT provider from env/config.

    Priority: OpenAI-compatible Whisper (VOICE_TOOLS_OPENAI_KEY / OPENAI_API_KEY / GROQ_API_KEY)
    Falls back to MockSTTProvider ONLY if no key configured (testing mode).
    """
    key = os.getenv("VOICE_TOOLS_OPENAI_KEY") or os.getenv("OPENAI_API_KEY") or os.getenv("GROQ_API_KEY")
    if key:
        base = os.getenv("STT_OPENAI_BASE_URL", "https://api.openai.com/v1")
        model = os.getenv("STT_OPENAI_MODEL", "whisper-1")
        try:
            provider = OpenAISTTProvider(api_key=key, base_url=base, model=model)
            logger.info(f"STT provider: {provider.name} (base={base}, model={model})")
            return provider
        except Exception as e:
            logger.error(f"Failed to init OpenAI STT provider: {e}")
            raise RuntimeError(f"STT provider init failed: {e}")
    logger.warning("No STT API key found (VOICE_TOOLS_OPENAI_KEY/OPENAI_API_KEY/GROQ_API_KEY) — using MockSTTProvider (testing only)")
    return MockSTTProvider()


def stt_provider_status() -> dict:
    """Return STT provider configuration status (no secrets exposed)."""
    key = os.getenv("VOICE_TOOLS_OPENAI_KEY") or os.getenv("OPENAI_API_KEY") or os.getenv("GROQ_API_KEY")
    if key:
        return {
            "configured": True,
            "type": "openai-compatible",
            "base_url": os.getenv("STT_OPENAI_BASE_URL", "https://api.openai.com/v1"),
            "model": os.getenv("STT_OPENAI_MODEL", "whisper-1"),
        }
    return {"configured": False, "type": "mock", "reason": "no_api_key"}


def create_tts_provider() -> TTSProvider:
    """Create TTS provider. Edge TTS is default (free, cloud)."""
    try:
        return EdgeTTSProvider(voice=os.getenv("TTS_EDGE_VOICE", "en-US-AriaNeural"))
    except Exception as e:
        logger.error(f"Failed to init TTS provider: {e}")
        raise

"""
Real STT E2E Test — run AFTER setting VOICE_TOOLS_OPENAI_KEY (or OPENAI_API_KEY/GROQ_API_KEY).

Usage:
  export VOICE_TOOLS_OPENAI_KEY="sk-..."  # real key, server-side only
  python3 scripts/test_real_stt.py

This sends a REAL audio file (recorded voice) through the full pipeline:
  browser audio bytes → Gateway → OpenAISTTProvider → transcript → HermesAgentAdapter → EdgeTTSProvider → audio response

All secrets stay in env (never printed/logged).
"""
import asyncio
import base64
import json
import os
import time
import wave

import websockets
import aiohttp

BASE = os.getenv("TEST_BASE", "https://gui-dramatically-children-parking.trycloudflare.com")
WS_URL = f"{BASE.replace('https', 'wss')}/api/ws"
API = f"{BASE}/api/v1"
TOKEN = os.getenv("HERMES_LIVE_TOKEN", "hermes-live-mvp-key")
H = {"Authorization": f"Bearer {TOKEN}"}


def make_test_audio(text="Hello Hermes, this is a real voice test through the microphone"):
    """Generate a WAV file with silence (placeholder for real mic recording).
    In real browser E2E, this would be MediaRecorder output (webm).
    For server-side test, we send a small valid audio file to verify STT call.
    """
    # 1 second of silence at 16kHz mono WAV
    path = "/tmp/real_stt_test.wav"
    with wave.open(path, "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00" * 16000 * 2)
    return path


async def main():
    # Check provider status (no secrets)
    async with aiohttp.ClientSession() as s:
        async with s.get(f"{API}/voice/status", headers=H) as r:
            status = await r.json()
    print("STT Provider:", status["stt"])
    if not status["stt"].get("configured"):
        print("ERROR: STT not configured. Set VOICE_TOOLS_OPENAI_KEY and restart gateway.")
        return

    # Load real audio (or generate test audio)
    audio_path = os.getenv("TEST_AUDIO_PATH", "/tmp/real_stt_test.wav")
    if not os.path.exists(audio_path):
        audio_path = make_test_audio()
    with open(audio_path, "rb") as f:
        audio_bytes = f.read()
    print(f"Audio input size: {len(audio_bytes)} bytes ({audio_path.split('.')[-1]})")

    # Pick mime from extension
    mime = "audio/wav" if audio_path.endswith(".wav") else "audio/webm"

    async with websockets.connect(WS_URL) as ws:
        await ws.recv()
        async with aiohttp.ClientSession() as s:
            async with s.post(f"{API}/voice/session", headers=H, json={"session_id": "realstt"}) as r:
                sess = await r.json()
        print(f"Session: {sess['session_id']} | STT={sess['stt']} | TTS={sess['tts']}")

        # Send real audio
        b64 = base64.b64encode(audio_bytes).decode()
        async with aiohttp.ClientSession() as s:
            async with s.post(f"{API}/voice/realstt/audio", headers=H, json={
                "session_id": "realstt", "audio": b64, "mime_type": mime
            }) as r:
                pass

        # Collect events
        transcript = None
        hermes_resp = None
        tts_size = 0
        events = []
        start = time.time()
        while time.time() - start < 45:
            try:
                m = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
            except asyncio.TimeoutError:
                continue
            t = m.get("type")
            events.append(t)
            if t == "message.user":
                transcript = m["payload"].get("text")
            elif t == "message.hermes":
                hermes_resp = m["payload"].get("text")
            elif t == "voice.audio":
                tts_size = len(base64.b64decode(m["payload"]["audio"]))
            elif t == "voice.error":
                print(f"VOICE ERROR: {json.dumps(m['payload'])}")
                break
            elif t == "voice.audio" and hermes_resp:
                break

        print("\n=== REAL STT E2E RESULTS ===")
        print(f"Events: {events}")
        print(f"STT Provider used: {sess['stt']}")
        print(f"Transcript: {transcript!r}")
        print(f"Hermes response: {hermes_resp!r}")
        print(f"TTS audio size: {tts_size} bytes")
        print(f"Playback: {'SUCCESS (voice.audio event emitted)' if tts_size > 0 else 'FAILED'}")
        print(f"\nRedacted env check: VOICE_TOOLS_OPENAI_KEY={'set' if os.getenv('VOICE_TOOLS_OPENAI_KEY') else 'unset'}")


if __name__ == "__main__":
    asyncio.run(main())

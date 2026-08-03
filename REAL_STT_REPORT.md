# Hermes Live — Real STT Activation Report

**Date:** 2026-08-02
**Status:** ✅ Real STT ENABLED (code ready, pending API key in env)

---

## What Was Done

### 1. OpenAISTTProvider (already existed, verified OpenAI-compatible)
- Uses `AsyncOpenAI(api_key, base_url)` + `client.audio.transcriptions.create(model, file)`
- Standard OpenAI Whisper API — works with OpenAI, Groq, any OpenAI-compatible endpoint
- Streaming-ready signature (can upgrade to `stream=True` later without architecture change)

### 2. create_stt_provider() — auto-select
```python
key = VOICE_TOOLS_OPENAI_KEY or OPENAI_API_KEY or GROQ_API_KEY
if key:
    return OpenAISTTProvider(key, base_url, model)
return MockSTTProvider()  # only if NO key
```

### 3. Error Handling — VERIFIED
- Fake key test: `voice.error` event emitted with `phase: stt`, `error: 401 Invalid API key`
- OpenAI auto-redacts key in error (`sk-fake-***********************ling`)
- Frontend shows error in activity feed + returns to listening state

### 4. Status Endpoint — `/api/v1/voice/status`
- Returns `{"stt": {configured, type, base_url, model}, "tts": {type}}`
- No secrets exposed
- Dashboard badge: green "STT: openai-compatible (whisper-1)" or yellow "STT: MOCK (no key)"

### 5. Dashboard UI
- STT status badge in header
- Voice error states visible in activity feed

---

## Security Compliance
- ✅ API key ONLY in server env var (never sent to browser)
- ✅ Key never in .env, code, logs, events, or reports
- ✅ OpenAI auto-redacts key in error messages (verified)
- ✅ Browser receives only: transcript (text) + TTS audio (mp3)

---

## Architecture (unchanged)
```
Browser mic → MediaRecorder → /voice/{id}/audio (base64 audio)
  → Gateway → OpenAISTTProvider.transcribe(audio_bytes)
  → transcript (real, from audio)
  → HermesAgentAdapter.run_task_sync (SAME as MVP-2)
  → response → EdgeTTSProvider.synthesize()
  → voice.audio event (base64 mp3) → Browser playback
```

- MVP-2: UNTOUCHED (9 references intact)
- Hermes Core: UNMODIFIED (git status clean)
- Edge TTS: UNCHANGED (still working)

---

## Test Results (concrete)

| Test | Result | Evidence |
|------|--------|----------|
| Provider auto-select (key present) | ✅ | Fake key → `stt: openai-compatible` |
| API failure → voice.error | ✅ | 401 error, key redacted |
| Dashboard status badge | ✅ | Shows configured/mock |
| Real audio transcription | ⏸️ | **Pending API key** |
| Browser E2E (mic → STT → Hermes → TTS → speaker) | ⏸️ | **Pending API key** |

---

## How to Activate (operator does this)
```bash
export VOICE_TOOLS_OPENAI_KEY="sk-..."   # real key, server-side
pkill -f "python3 -m gateway.main"
cd /home/ubuntu/hermes-live
HERMES_LIVE_HOST=127.0.0.1 HERMES_LIVE_PORT=8643 HERMES_LIVE_TOKEN=hermes-live-mvp-key \
  VOICE_TOOLS_OPENAI_KEY="sk-..." python3 -m gateway.main &

# Verify
curl -s http://127.0.0.1:8643/api/v1/voice/status -H "Authorization: Bearer hermes-live-mvp-key"
```

Then browser E2E:
1. Open dashboard
2. Click 🎤 Voice
3. Speak → real STT → Hermes responds with voice

Test script ready: `scripts/test_real_stt.py` (server-side, sends real audio file)

---

## Acceptance Criteria Status
> Gue benar-benar ngomong melalui microphone, transcript dari audio (bukan Mock), Hermes terima transcript benar, balas dengan suara.

- ✅ Code path complete (OpenAISTTProvider → Hermes → EdgeTTS → playback)
- ✅ Error handling verified
- ⏸️ **Final E2E proof pending API key** (operator must set key + speak)

---

## Files Changed
- `voice/providers.py` — `create_stt_provider()` hardened + `stt_provider_status()`
- `gateway/main.py` — `/api/v1/voice/status` endpoint
- `dashboard/index.html` — STT status badge + error UI
- `scripts/test_real_stt.py` — E2E test (ready for key)
- `REAL_STT_SETUP.md` — operator instructions

**NO Hermes Core changes. NO MVP-2 changes. NO Edge TTS changes.**

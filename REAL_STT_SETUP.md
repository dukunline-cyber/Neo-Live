# Hermes Live — Real STT Activation

## Status
- ✅ `OpenAISTTProvider` implemented (OpenAI-compatible Whisper API)
- ✅ `create_stt_provider()` auto-selects real provider if key in env
- ✅ Error handling verified (fake key → `voice.error` event, key redacted by OpenAI)
- ✅ Dashboard shows STT status badge (configured/mock)
- ⏸️ **Real STT NOT ACTIVE** — no API key in env

## How to Activate (you do this — don't share key with me)

### Option A: OpenAI Whisper
```bash
export VOICE_TOOLS_OPENAI_KEY="sk-..."   # your real OpenAI key
# OR
export OPENAI_API_KEY="sk-..."
```

### Option B: Groq Whisper (free tier)
```bash
export GROQ_API_KEY="gsk_..."
export STT_OPENAI_BASE_URL="https://api.groq.com/openai/v1"
export STT_OPENAI_MODEL="whisper-large-v3-turbo"
```

### Restart gateway with key
```bash
# Kill current gateway
pkill -f "python3 -m gateway.main"
# Restart with env var
cd /home/ubuntu/hermes-live
HERMES_LIVE_HOST=127.0.0.1 HERMES_LIVE_PORT=8643 HERMES_LIVE_TOKEN=hermes-live-mvp-key \
  VOICE_TOOLS_OPENAI_KEY="sk-..." python3 -m gateway.main &
```

### Verify
```bash
curl -s http://127.0.0.1:8643/api/v1/voice/status \
  -H "Authorization: Bearer hermes-live-mvp-key"
# Should show: {"stt":{"configured":true,"type":"openai-compatible",...},"tts":{"type":"edge-tts"}}
```

## Run Real E2E Test
```bash
# Server-side test (sends test audio through STT)
export VOICE_TOOLS_OPENAI_KEY="sk-..."
cd /home/ubuntu/hermes-live
python3 scripts/test_real_stt.py

# Browser E2E (you do this manually):
# 1. Open https://gui-dramatically-children-parking.trycloudflare.com
# 2. Click 🎤 Voice
# 3. Speak into microphone
# 4. Hermes should transcribe + respond with voice
```

## Security Notes
- Key stays in env var ONLY — never in .env, code, logs, events, or reports
- OpenAI auto-redacts key in error messages (verified: `sk-fake-***********************ling`)
- Browser never receives key (only transcript + audio)

## Architecture (unchanged)
```
Browser mic → MediaRecorder → /voice/{id}/audio
  → Gateway → OpenAISTTProvider.transcribe(audio_bytes)
  → transcript → HermesAgentAdapter (same as MVP-2)
  → response → EdgeTTSProvider.synthesize()
  → voice.audio event → Browser playback
```

## Test Results So Far
| Test | Result |
|------|--------|
| Provider auto-select (key present) | ✅ (fake key → openai-compatible) |
| API call failure → voice.error | ✅ (401, key redacted) |
| Dashboard STT status badge | ✅ |
| Real audio transcription | ⏸️ Pending key |

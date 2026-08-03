# Hermes Live — MVP-1 Voice Diagnosis (Pre-Fix Debug)

**Date:** 2026-08-02
**Status:** Browser audio bug FOUND + FIXED. Real STT still Mock (unproven).

---

## Test Results (concrete)

### TTS Backend — PASS
- EdgeTTSProvider.synthesize() → 23904–47808 bytes
- Format: **MP3** (MPEG ADTS Layer III, 48 kbps, 24 kHz, mono)
- Magic: `ff f3 64 c4` (valid MP3 frame)
- Saved: /tmp/tts_test.mp3, /tmp/voice_audio_from_event.mp3, /tmp/downloaded_voice.mp3

### HTTP Audio Transport — PASS
- Gateway emits `voice.audio` event with `{audio: base64, mime: "audio/mpeg"}`
- WebSocket broadcast works (server-side events reach browser)
- Activity feed updates on voice events

### Browser Playback — FAIL → FIXED
- **Bug:** `playVoiceAudio(payload.payload.audio)` → `payload.payload` is undefined
  - Gateway sends: `{type, payload: {audio, mime, ...}}`
  - Browser: `const {type, payload} = msg` → `payload = {audio, mime, ...}`
  - Code accessed `payload.payload.audio` → undefined → JS error → no sound
- **Fix:** `playVoiceAudio(payload.audio)` + `payload.phase` for errors
- **Verified:** Playwright headless Chromium → `play()` called 2x, no errors

### Autoplay/User-Gesture — PASS
- No console errors (user navigation + 🎤 click = valid activation)
- Chrome allows play() after WS event

### Audio Download + Manual Play — PASS
- Downloaded 30816 bytes valid MP3
- ffprobe: Duration 5.14s, 48 kbps — playable in any player

### Real STT E2E — FAIL (Mock only)
- MockSTTProvider returns hardcoded string, ignores audio bytes
- Browser mic → real STT → Hermes → TTS → speaker NOT PROVEN
- Needs cloud STT key (OpenAI/Groq Whisper) to verify

---

## Exact Failure Points

| # | Location | Bug | Fix |
|---|----------|-----|-----|
| 1 | dashboard/index.html:374 | `payload.payload.audio` (double nesting) | `payload.audio` |
| 2 | dashboard/index.html:376 | `payload.payload.phase` | `payload.phase` |
| 3 | voice/providers.py MockSTTProvider | STT mock, no real transcription | Needs cloud key (deferred) |

---

## Minimal Fix (applied)
```diff
  } else if (type === 'voice.audio') {
-     playVoiceAudio(payload.payload.audio);
+     playVoiceAudio(payload.audio);
  } else if (type === 'voice.error') {
-     addActivity('voice', payload.session_id, `❌ Voice error: ${payload.payload.phase}...`);
+     addActivity('voice', payload.session_id, `❌ Voice error: ${payload.phase}...`);
  }
```

---

## Conclusion
- **Browser audio output: NOW WORKING** (was blocked by payload nesting bug)
- **TTS pipeline: VERIFIED END-TO-END** (text → Edge TTS → MP3 → browser play)
- **Real STT: UNVERIFIED** (Mock provider, no audio transcription)
- MVP-1 "normal voice conversation" T1 from previous report = INVALID (STT was Mock)

## Next Step (when authorized)
- Add `VOICE_TOOLS_OPENAI_KEY` or `GROQ_API_KEY` to `.env`
- `OpenAISTTProvider` auto-selected by `create_stt_provider()`
- Re-run MVP-1 verification with real audio

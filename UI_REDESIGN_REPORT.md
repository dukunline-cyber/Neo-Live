# Hermes Live — UI/UX Redesign: Implementation Report

**Date:** 2026-08-03
**Scope:** Frontend ONLY (`dashboard/index.html`). Backend UNTOUCHED.
**MVP-2 backend:** Intact (verified: tasks endpoint OK, git status clean).

---

## What Changed

Single file rewritten: `dashboard/index.html` (30KB → command-center layout).
No backend, no adapter, no voice module, no gateway edits.

---

## New Layout (command-center, not admin dashboard)

```
┌─────────────────────────────────────────────────────────┐
│ TOPBAR: HERMES LIVE | badges (STT/TTS/Hermes) | Live pill │
├──────────────┬────────────────────────┬──────────────────┤
│ LEFT         │ CENTER (HERO)           │ RIGHT (LIVE TASK)│
│ Conversation │ Orb + waveform          │ Task card        │
│ user/hermes  │ State label             │ Agent→Tool tree  │
│ bubbles      │ Transcript              │ Timeline         │
│              │ Hermes response         │ Stop/Cancel      │
│              │ 🎤 mic (center)         │                  │
├──────────────┴────────────────────────┴──────────────────┤
│ BOTTOM: LIVE ACTIVITY (telemetry stream)                  │
└─────────────────────────────────────────────────────────┘
```

---

## UI State Machine (hero)

`READY → LISTENING → TRANSCRIBING → THINKING → SPEAKING → LISTENING`
Parallel: `WORKING` (task active)
`ERROR` (voice error) · `INTERRUPTED` (barge-in)

Visuals:
- Orb with pulsing rings (listening), spinning core (thinking), glow (speaking)
- Canvas waveform: real mic input (AnalyserNode) while listening, synthetic equalizer while speaking
- State label uppercase, color-coded

---

## Event → UI Map (existing schema, zero backend change)

| Event | UI |
|-------|-----|
| voice.listening/transcribing/thinking/speaking/idle | Hero state |
| voice.audio | playVoiceAudio + equalizer pulse |
| voice.error | ERROR state + readable message |
| message.user | Conversation bubble + transcript |
| message.hermes | Conversation bubble + hero response |
| message.delta | stream into hero response |
| task.created/started/completed/failed/cancelled | Task card + state |
| tool.started/completed/failed | Tool node in tree + activity |
| agent.started/completed | Agent node + activity |
| system.connected/disconnected | Live pill |

---

## Voice UX

- Push-to-talk (toggle mic button; hold-ready via pointer events)
- Barge-in: `/voice/{id}/stop` → SPEAKING → LISTENING
- Waveform: real-time mic analyser
- Streaming transcript: `message.delta` → hero response
- Mic permission hint if denied
- STT/TTS error state visible
- Conversation continuity across commands

---

## Visual Direction

- Dark-first (`#0a0e14`), layered panels
- Single accent (cyan `#4dd0e1`), restrained glow
- System font, large readable response, mono for IDs
- CSS transitions 150–400ms, orb pulse, ring expand, equalizer
- NO neon overload, NO fake metrics, NO progress bars
- Responsive: desktop 3-col grid; mobile single-col + bottom mic FAB

---

## Tests (Playwright, headless Chromium)

| Check | Result |
|-------|--------|
| Hero orb + mic present | ✅ |
| 3 panels (conv/task/activity) | ✅ |
| State machine (SPEAKING/THINKING) | ✅ |
| Transcript appears | ✅ |
| Conversation bubbles (user/hermes) | ✅ (4 msgs) |
| Task card created | ✅ |
| Tool node in tree | ✅ |
| Activity stream (telemetry) | ✅ (2+ events) |
| Badges (STT/TTS/Hermes model) | ✅ |
| Mobile responsive (390px) | ✅ (FAB shown, activity hidden, 1-col) |
| Interrupt/barge-in | ✅ (state returns to ready) |
| Backend MVP-2 intact | ✅ (git clean, /tasks OK) |

---

## Deployed

- Dashboard served via proxy (`:8090`) → external: `https://gui-dramatically-children-parking.trycloudflare.com`
- Verified: external tunnel returns new UI (orb, mic-fab, HERMES LIVE)

---

## Acceptance Criteria

✅ Opening Hermes Live = AI command interface (orb + voice state, not admin panel)
✅ voice → transcript → hear Hermes → task starts → watch agent/tool → interrupt → next command
✅ Backend MVP-2 tests intact (no backend touch)

## Non-goals respected

- NO wake word / always-on mic
- NO chain-of-thought display
- NO fake progress
- NO DB/Redis/new infra
- NO backend/core/adapter changes

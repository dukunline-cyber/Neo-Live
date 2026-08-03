# Hermes Live — UI/UX Redesign Plan

**Date:** 2026-08-03
**Scope:** Frontend ONLY (`dashboard/index.html`). Backend/MVP-2 architecture UNTOUCHED.
**Constraint:** No new infrastructure, no DB, no backend changes. Use existing event schema + WebSocket.

---

## 1. Product Vision (locked)

**Voice-first AI operating interface** — JARVIS-like command center, modern/minimal/functional.
NOT a monitoring dashboard that happens to have voice.

---

## 2. UI State Machine (Hermes hero)

Primary states (single source of truth: `voiceState`):
```
READY → LISTENING → TRANSCRIBING → THINKING → SPEAKING → LISTENING (loop)
                                  ↓
                              WORKING (task active, parallel to voice)
READY ← ERROR ← (any state)
INTERRUPTED (user barge-in while SPEAKING → back to LISTENING)
```

State → visual mapping:
| State | Visual |
|-------|--------|
| READY | idle orb, soft pulse, "Say 'Hermes' or tap mic" |
| LISTENING | expanding rings, waveform active, mic red |
| TRANSCRIBING | waveform frozen, "…" shimmer |
| THINKING | orb spinning, subtle glow |
| WORKING | orb amber, task tree animating |
| SPEAKING | orb blue glow, equalizer bars |
| INTERRUPTED | flash, back to LISTENING |
| ERROR | orb red, error text, retry hint |

---

## 3. Component Tree (new layout)

```
<App>  (grid: desktop command-center / mobile stack)
├── <TopBar>
│   ├── Logo + "HERMES LIVE"
│   ├── <ConnectionPill>  (connected/disconnected)
│   ├── <ProviderBadges> (STT | TTS | Hermes model @ provider)
│   └── <MicButton> (push-to-talk / stop)  [sticky, always visible]
├── <Center — HERMES HERO>   (main, flex-1)
│   ├── <HermesOrb>  (animated state indicator + waveform canvas)
│   ├── <StateLabel> (READY / LISTENING / …)
│   ├── <TranscriptBubble> (live user transcript — streaming if supported)
│   ├── <HermesResponse> (last spoken response, large readable)
│   └── <MicPermissionHint> (if denied)
├── <Left — CONVERSATION>  (session, scroll)
│   ├── <MessageList>
│   │   ├── <UserMsg> (transcript)
│   │   └── <HermesMsg> (response)
│   └── <HistoryCompact> (previous turns)
├── <Right — LIVE TASK>  (when task exists)
│   ├── <TaskHeader> (name, state pill, stop/cancel)
│   ├── <AgentTree> (agent → tool hierarchy)
│   │   ├── <AgentNode> (started/completed)
│   │   └── <ToolNode> (running/completed/failed + duration)
│   └── <TaskTimeline> (created→started→tools→completed)
└── <Bottom — LIVE ACTIVITY>  (secondary, collapsible)
    └── <EventStream> (tool/agent/task/system telemetry ONLY — no CoT)
```

---

## 4. Event → UI State Map (existing schema, no backend change)

| Backend Event | UI Action |
|---------------|-----------|
| `voice.listening` | HermesOrb → LISTENING, StateLabel update |
| `voice.transcribing` | StateLabel → TRANSCRIBING, freeze waveform |
| `voice.thinking` | StateLabel → THINKING, orb spin |
| `voice.speaking` | StateLabel → SPEAKING, equalizer on |
| `voice.idle` | StateLabel → READY |
| `voice.audio` | playVoiceAudio(b64) + equalizer pulse |
| `voice.error` | StateLabel → ERROR, show phase+error |
| `voice.session.created` | init session |
| `message.user` | push UserMsg (transcript) to Conversation |
| `message.hermes` | push HermesMsg (response) to Conversation + HermesResponse hero |
| `message.delta` | append to active HermesMsg (streaming text) |
| `task.created` | create TaskHeader + AgentTree root, StateLabel → WORKING |
| `task.started` | TaskHeader state → running |
| `task.completed` | TaskHeader → completed, timeline close |
| `task.failed/cancelled` | TaskHeader → failed/cancelled |
| `tool.started` | ToolNode add (running) under current agent |
| `tool.completed` | ToolNode → completed + duration |
| `tool.failed` | ToolNode → failed |
| `agent.started` | AgentNode add |
| `agent.completed` | AgentNode → completed |
| `system.connected/disconnected` | ConnectionPill |

---

## 5. Voice UX (per brief)

- **Push-to-talk**: MicButton hold (desktop) / tap (mobile) to start; release/tap again to stop. (Current impl is toggle — keep toggle, add hold via pointer events.)
- **Barge-in**: `/voice/{id}/stop` or `/interrupt` → SPEAKING → LISTENING, cancel TTS playback (already works).
- **Waveform**: `<canvas>` real-time mic analyser (getUserMedia → AnalyserNode) for LISTENING; synthetic equalizer for SPEAKING.
- **Streaming transcript**: `message.delta` already streamed from Hermes → show in TranscriptBubble/HermesResponse. (STT streaming not yet — batch; show full transcript on `message.user`.)
- **Mic permission**: explicit hint if `getUserMedia` rejects.
- **STT/TTS error**: ERROR state + readable message (from `voice.error`).
- **Continuity**: Conversation panel keeps history across commands.

---

## 6. Visual Direction

- Dark-first (`#0a0e14` base, layered panels `#11161f` / `#161c28`)
- Accent: restrained cyan/blue (`#4dd0e1` or `#58a6ff`), single glow source
- Typography: system-ui / Inter; large readable response, small mono for IDs
- Animations: CSS transitions 150–300ms; orb pulse, ring expand, equalizer bars
- NO neon overload, NO fake metrics, NO progress bars (real timeline only)
- Responsive: desktop 3-col grid (center hero dominant); mobile single-column stack with bottom mic FAB

---

## 7. Implementation Steps (ordered)

1. Rewrite `index.html` layout: TopBar + Center/Hero + Left/Conversation + Right/Task + Bottom/Activity
2. CSS: design tokens, orb/waveform/equalizer, state classes, responsive grid
3. JS: `AppState` (voiceState, conversation[], tasks Map, activeTask)
4. `handleMessage` → route to component renderers (keep event logic, change DOM targets)
5. `HermesOrb` + waveform canvas + equalizer
6. Conversation renderer (user/hermes bubbles)
7. Task tree renderer (agent/tool nodes)
8. Activity stream (telemetry only)
9. MicButton push-to-talk + barge-in + permission hint
10. Animations/transitions polish
11. Mobile responsive pass
12. Playwright E2E: voice command → transcript → Hermes voice → task → tool events → interrupt → 2nd command

---

## 8. Acceptance (from brief)

Opening Hermes Live = AI command interface, not admin panel.
Flow: voice → transcript → hear Hermes → task starts → watch agent/tool live → interrupt → next command.
Backend MVP-2 tests remain intact (no backend touch).

---

## 9. Non-goals (hard constraints)

- NO wake word / always-on mic
- NO chain-of-thought display
- NO fake progress
- NO DB/Redis/new infra
- NO backend/adapter/core changes

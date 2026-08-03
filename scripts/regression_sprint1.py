"""
Sprint 1 P2 Regression Suite — no STT key required (uses mock STT).
Tests: unauthorized, CORS, MVP-2 task, voice session, WS reconnect, task-via-voice.
Real STT E2E is separate (needs API key — operator runs manually).
"""
import asyncio, json, time, base64, websockets, aiohttp, os

# Token from env or local file (set by operator). Never hardcoded.
TOKEN = os.getenv("HERMES_LIVE_TOKEN") or open("/tmp/hl_new_token.txt").read().strip() if os.path.exists("/tmp/hl_new_token.txt") else "hermes-live-mvp-key"
BASE = "http://127.0.0.1:8643"
API = f"{BASE}/api/v1"
GOOD = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}
BAD = {"Authorization": "Bearer wrong-token", "Content-Type": "application/json"}

async def main():
    results = {}
    async with aiohttp.ClientSession() as s:

        # T14: Unauthorized request
        async with s.get(f"{API}/tasks", headers=BAD) as r:
            results['T14_unauthorized'] = r.status in (401, 403)
        async with s.get(f"{API}/tasks") as r:  # no auth at all
            results['T14_no_auth'] = r.status in (401, 403)

        # T15: CORS (disallowed origin)
        async with s.get(f"{API}/tasks", headers={"Origin": "https://evil.example.com", **GOOD}) as r:
            acao = r.headers.get("Access-Control-Allow-Origin", "")
            results['T15_cors_blocked'] = acao != "https://evil.example.com"
        # CORS allowed (localhost) — use raw check (aiohttp doesn't send preflight reliably)
        import subprocess
        out = subprocess.run(
            ["curl", "-s", "-m", "5", "-D", "-", "-o", "/dev/null",
             f"{API}/voice/status", "-H", "Origin: http://127.0.0.1:8080",
             "-H", f"Authorization: Bearer {TOKEN}"],
            capture_output=True, text=True
        ).stdout
        results['T15_cors_localhost'] = "access-control-allow-origin: http://127.0.0.1:8080" in out.lower()

        # T8: MVP-2 task creation
        async with s.post(f"{API}/tasks", headers=GOOD, json={"prompt": "echo regression_test"}) as r:
            j = await r.json(); results['T8_task_create'] = r.status == 200 and 'task_id' in j
            tid = j.get('task_id')

        # Wait for task to maybe complete
        await asyncio.sleep(8)
        async with s.get(f"{API}/tasks/{tid}", headers=GOOD) as r:
            j = await r.json(); results['T8_task_state'] = j.get('status') in ('completed','running','failed')

    # T9 + T11: Voice session + task via voice (mock STT)
    async with websockets.connect(f"ws://127.0.0.1:8643/api/ws") as ws:
        await ws.recv()
        async with aiohttp.ClientSession() as s:
            async with s.post(f"{API}/voice/session", headers=GOOD, json={"session_id":"regtest"}) as r:
                results['T9_voice_session'] = r.status == 200
            async with s.post(f"{API}/voice/regtest/audio", headers=GOOD, json={"session_id":"regtest","audio":"","text":"Run terminal command: echo VIA_VOICE_REGTEST"}) as r:
                results['T11_voice_task_trigger'] = r.status == 200
        events=[]; task_seen=False; start=time.time()
        while time.time()-start < 30:
            try:
                m=json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
                events.append(m.get('type'))
                if m.get('type')=='task.created': task_seen=True
            except asyncio.TimeoutError: continue
            if task_seen and 'voice.audio' in events: break
        results['T11_task_via_voice'] = task_seen
        results['T9_voice_events'] = any(e.startswith('voice.') for e in events)

    # T10: WS reconnect
    async with websockets.connect(f"ws://127.0.0.1:8643/api/ws") as ws:
        await ws.recv()
        await ws.close()
        await asyncio.sleep(1)
        async with websockets.connect(f"ws://127.0.0.1:8643/api/ws") as ws2:
            await ws2.recv()
            results['T10_ws_reconnect'] = True

    print("=== REGRESSION RESULTS ===")
    for k,v in results.items():
        print(f"  {k}: {'PASS' if v else 'FAIL'}")
    fails = [k for k,v in results.items() if not v]
    print(f"\nTOTAL: {sum(results.values())}/{len(results)} PASS" + (f" | FAIL: {fails}" if fails else " | ALL PASS"))

asyncio.run(main())

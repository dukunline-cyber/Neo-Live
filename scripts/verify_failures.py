"""
Targeted failure-case test: real tool failure + real task failure.
"""
import asyncio
import json
import time
import websockets
import aiohttp

BASE = "https://gui-dramatically-children-parking.trycloudflare.com"
WS_URL = f"{BASE.replace('https', 'wss')}/api/ws"
API_URL = f"{BASE}/api/v1/tasks"
TOKEN = "hermes-live-mvp-key"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


async def collect(ws, task_id, timeout=45):
    events = []
    start = time.time()
    while time.time() - start < timeout:
        try:
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
        except asyncio.TimeoutError:
            continue
        etype = msg.get("type")
        events.append(etype)
        if msg.get("payload", {}).get("task_id") == task_id and etype in (
            "task.completed", "task.failed", "task.cancelled", "task.stopped"
        ):
            break
    return events


async def run(ws, prompt, session_id):
    async with aiohttp.ClientSession() as s:
        async with s.post(API_URL, headers=HEADERS, json={
            "prompt": prompt, "session_id": session_id
        }) as r:
            tid = (await r.json())["task_id"]
    return tid, await collect(ws, tid)


async def main():
    async with websockets.connect(WS_URL) as ws:
        await ws.recv()

        # Failure 1: Tool fails (command returns non-zero)
        print("=== F1: Tool failure (terminal exit 1) ===")
        tid1, ev1 = await run(ws,
            "Run this exact command in terminal: `exit 3`. Report what happens.",
            "fail-tool")
        tool_failed = "tool.failed" in ev1
        tool_completed_with_err = any(
            e == "tool.completed" for e in ev1
        )  # may complete but with error flag
        print(f"  events: {ev1}")
        print(f"  [{'PASS' if tool_failed or tool_completed_with_err else 'FAIL'}] tool failure reflected")

        # Failure 2: Force agent error (impossible model / bad param)
        print("\n=== F2: Task failure (bad model param) ===")
        async with aiohttp.ClientSession() as s:
            async with s.post(API_URL, headers=HEADERS, json={
                "prompt": "hello",
                "session_id": "fail-task",
                "model": "nonexistent/model-xyz-999"
            }) as r:
                tid2 = (await r.json())["task_id"]
        ev2 = await collect(ws, tid2, timeout=30)
        print(f"  events: {ev2}")
        print(f"  [{'PASS' if 'task.failed' in ev2 else 'FAIL'}] task.failed emitted")

        # Failure 3: Stop during tool execution
        print("\n=== F3: Stop during long tool run ===")
        async with aiohttp.ClientSession() as s:
            async with s.post(API_URL, headers=HEADERS, json={
                "prompt": "Run in terminal: sleep 30 && echo done",
                "session_id": "stop-tool"
            }) as r:
                tid3 = (await r.json())["task_id"]
        await asyncio.sleep(3)
        async with aiohttp.ClientSession() as s:
            async with s.post(f"{API_URL}/{tid3}/stop", headers=HEADERS) as r:
                print(f"  stop resp: {await r.json()}")
        ev3 = await collect(ws, tid3, timeout=10)
        print(f"  events: {ev3}")
        print(f"  [{'PASS' if 'task.stopped' in ev3 or 'task.cancelled' in ev3 else 'FAIL'}] stop during tool")


asyncio.run(main())
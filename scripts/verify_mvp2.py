"""
Hermes Live MVP-2 Verification Suite
Tests full lifecycle + failure cases via external browser-equivalent client.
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

results = []


def log_result(name, passed, detail=""):
    status = "PASS" if passed else "FAIL"
    results.append((name, passed, detail))
    print(f"[{status}] {name} — {detail}")


async def collect_events(ws, task_id, timeout=45):
    """Collect all events for a task until terminal state."""
    events = []
    start = time.time()
    while time.time() - start < timeout:
        try:
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
        except asyncio.TimeoutError:
            continue
        etype = msg.get("type")
        if etype in ("task.created", "task.started", "tool.started", "tool.completed",
                     "message.delta", "task.completed", "task.failed", "task.cancelled",
                     "task.stopped", "agent.started", "agent.spawned"):
            events.append(etype)
            if task_id and msg.get("payload", {}).get("task_id") == task_id:
                if etype in ("task.completed", "task.failed", "task.cancelled", "task.stopped"):
                    break
    return events


async def run_task(ws, prompt, session_id, expect_tool=False):
    """Create a task and collect its events."""
    async with aiohttp.ClientSession() as s:
        async with s.post(API_URL, headers=HEADERS, json={
            "prompt": prompt, "session_id": session_id
        }) as r:
            data = await r.json()
            task_id = data["task_id"]

    events = await collect_events(ws, task_id)
    return task_id, events


async def main():
    async with websockets.connect(WS_URL) as ws:
        await ws.recv()  # welcome

        # ── TEST 1: Happy path with tool execution ──
        print("\n=== TEST 1: Happy path + tool execution ===")
        tid1, ev1 = await run_task(
            ws,
            "Run: echo HELLO_FROM_TOOL via terminal and tell me the output.",
            "verify-tool"
        )
        has_created = "task.created" in ev1
        has_started = "task.started" in ev1
        has_tool_started = "tool.started" in ev1
        has_tool_completed = "tool.completed" in ev1
        has_completed = "task.completed" in ev1
        log_result("T1 task.created", has_created)
        log_result("T1 task.started", has_started)
        log_result("T1 tool.started (REAL tool exec)", has_tool_started, f"events={ev1}")
        log_result("T1 tool.completed", has_tool_completed)
        log_result("T1 task.completed", has_completed)

        # ── TEST 2: Task failure (invalid/forced error) ──
        print("\n=== TEST 2: Task failure ===")
        tid2, ev2 = await run_task(
            ws,
            "Call a function that does not exist: xyz_nonexistent_12345()",
            "verify-fail"
        )
        has_failed = "task.failed" in ev2
        log_result("T2 task.failed emitted", has_failed, f"events={ev2}")

        # ── TEST 3: Stop task (cancel mid-run) ──
        print("\n=== TEST 3: Stop task ===")
        async with aiohttp.ClientSession() as s:
            async with s.post(API_URL, headers=HEADERS, json={
                "prompt": "Count from 1 to 100000 slowly and explain each number.",
                "session_id": "verify-stop"
            }) as r:
                tid3 = (await r.json())["task_id"]
        # Wait for start then stop
        await asyncio.sleep(2)
        async with aiohttp.ClientSession() as s:
            async with s.post(f"{API_URL}/{tid3}/stop", headers=HEADERS) as r:
                stop_resp = await r.json()
        ev3 = await collect_events(ws, tid3, timeout=10)
        log_result("T3 stop returns status", stop_resp.get("status") == "stopped")
        log_result("T3 task.stopped/cancelled emitted",
                   "task.stopped" in ev3 or "task.cancelled" in ev3, f"events={ev3}")

        # ── TEST 4: WebSocket reconnect ──
        print("\n=== TEST 4: WS reconnect ===")
        # Close and reopen
        await ws.close()
        async with websockets.connect(WS_URL) as ws2:
            welcome = await ws2.recv()
            reconnected = "welcome" in json.loads(welcome).get("type", "")
            # Create task on new connection
            tid4, ev4 = await run_task(ws2, "Say OK", "verify-reconnect")
            log_result("T4 WS reconnect welcome", reconnected)
            log_result("T4 task works after reconnect", "task.completed" in ev4)

        # ── TEST 5: Verify tool events are REAL (not synthetic) ──
        print("\n=== TEST 5: Tool event authenticity ===")
        # The tool.started must come from Hermes tool_progress_callback
        # We verify by checking the tool name is a real Hermes tool (terminal/execute_code/etc)
        real_tools = {"terminal", "execute_code", "read_file", "search_files", "web_search",
                      "web_extract", "write_file", "patch", "vision_analyze", "memory", "todo",
                      "skill_view", "skill_manage", "delegate_task", "process", "clarify", "cronjob"}
        # Re-run tool task and capture tool names
        async with aiohttp.ClientSession() as s:
            async with s.post(API_URL, headers=HEADERS, json={
                "prompt": "Use the terminal tool to run: echo REAL_TOOL_CHECK",
                "session_id": "verify-realtool"
            }) as r:
                tid5 = (await r.json())["task_id"]

        tool_names = []
        start = time.time()
        async with websockets.connect(WS_URL) as ws3:
            await ws3.recv()
            while time.time() - start < 45:
                try:
                    msg = json.loads(await asyncio.wait_for(ws3.recv(), timeout=5))
                except asyncio.TimeoutError:
                    continue
                if msg.get("type") == "tool.started":
                    tool_names.append(msg["payload"].get("tool"))
                if msg.get("type") == "task.completed":
                    break
        is_real = any(t in real_tools for t in tool_names) if tool_names else False
        log_result("T5 tool names are REAL Hermes tools", is_real, f"tools={tool_names}")

    # ── Summary ──
    print("\n" + "="*60)
    print("VERIFICATION SUMMARY")
    print("="*60)
    passed = sum(1 for _, p, _ in results if p)
    total = len(results)
    for name, p, detail in results:
        print(f"  [{'✓' if p else '✗'}] {name}")
    print(f"\n{passed}/{total} checks passed")
    return passed == total


if __name__ == "__main__":
    ok = asyncio.run(main())
    exit(0 if ok else 1)
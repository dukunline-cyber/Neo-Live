"""
WebSocket test client for Hermes Live Gateway.
Connects, subscribes, creates a task, prints live events.
"""
import asyncio
import json
import sys
import websockets  # pip install websockets


WS_URL = "ws://127.0.0.1:8643/api/ws"
API_URL = "http://127.0.0.1:8643/api/v1/tasks"
TOKEN = "hermes-live-mvp-key"


async def main():
    async with websockets.connect(WS_URL) as ws:
        # Receive welcome
        welcome = await ws.recv()
        print(f"WELCOME: {welcome}")

        # Create a task via HTTP
        import aiohttp
        async with aiohttp.ClientSession() as session:
            async with session.post(
                API_URL,
                headers={"Authorization": f"Bearer {TOKEN}"},
                json={"prompt": "List 3 programming languages in 1 line each.", "session_id": "ws-test"}
            ) as resp:
                data = await resp.json()
                task_id = data["task_id"]
                print(f"TASK CREATED: {task_id}")

        # Listen for events for ~30s
        print("\n=== LIVE EVENTS ===")
        try:
            while True:
                msg = await asyncio.wait_for(ws.recv(), timeout=30)
                event = json.loads(msg)
                etype = event.get("type")
                payload = event.get("payload", {})
                if etype == "message.delta":
                    # Print deltas inline
                    print(payload.get("delta", ""), end="", flush=True)
                else:
                    print(f"\n[{etype}] {json.dumps(payload)[:200]}")
                if etype in ("task.completed", "task.failed", "task.cancelled"):
                    print("\n=== TASK DONE ===")
                    break
        except asyncio.TimeoutError:
            print("\nTimeout waiting for events")


if __name__ == "__main__":
    asyncio.run(main())
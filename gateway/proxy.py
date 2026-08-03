"""
Simple reverse proxy for Hermes Live.
Proxies:
  /         → dashboard (127.0.0.1:8080)
  /api/*    → gateway (127.0.0.1:8643)
  /ws       → gateway WS (127.0.0.1:8643)
"""
from __future__ import annotations
import os
import httpx
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
import uvicorn

DASHBOARD_URL = "http://127.0.0.1:8080"
GATEWAY_URL = "http://127.0.0.1:8643"

app = FastAPI()

# CORS for proxy (dashboard + API forwarder). Restricted origins, env-overridable for dev.
_CORS_RAW = os.getenv("HERMES_LIVE_CORS_ORIGINS", "http://127.0.0.1:8080,http://localhost:8080")
_ALLOWED_ORIGINS = [o.strip() for o in _CORS_RAW.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

@app.get("/health")
async def health():
    return {"status": "ok", "proxy": True}

# Static dashboard (GET / and non-/api paths)
@app.api_route("/{path:path}", methods=["GET", "HEAD"])
async def proxy_dashboard(path: str, request: Request):
    if path.startswith("api/"):
        return await proxy_gateway(request)
    url = f"{DASHBOARD_URL}/{path}"
    async with httpx.AsyncClient() as client:
        resp = await client.get(url, follow_redirects=True)
        return Response(content=resp.content, status_code=resp.status_code, headers=dict(resp.headers))

@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def proxy_gateway(request: Request):
    path = request.url.path
    url = f"{GATEWAY_URL}{path}"
    body = await request.body()
    headers = {k: v for k, v in request.headers.items() if k.lower() not in ("host", "content-length")}
    async with httpx.AsyncClient() as client:
        resp = await client.request(
            method=request.method,
            url=url,
            content=body,
            headers=headers,
            params=request.query_params,
        )
        return Response(content=resp.content, status_code=resp.status_code, headers=dict(resp.headers))

@app.websocket("/api/ws")
async def proxy_ws(websocket: WebSocket):
    await websocket.accept()
    import websockets
    async with websockets.connect(f"{GATEWAY_URL.replace('http', 'ws')}/api/ws") as upstream:
        async def forward_in():
            try:
                while True:
                    data = await websocket.receive_text()
                    await upstream.send(data)
            except Exception:
                pass
        async def forward_out():
            try:
                while True:
                    data = await upstream.recv()
                    await websocket.send_text(data)
            except Exception:
                pass
        import asyncio
        await asyncio.gather(forward_in(), forward_out(), return_exceptions=True)

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8090, log_level="info")
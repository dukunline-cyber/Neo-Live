"""
Hermes Live Gateway
===================

FastAPI + WebSocket gateway that connects to Hermes Agent and provides
real-time event streaming to web dashboards.

Architecture:
- Runs as a standalone service on port 8643
- Integrates with Hermes via:
  1. API Server (/v1/runs + SSE) - for MVP-0/2
  2. Direct AIAgent with callbacks - for more control
  3. HookRegistry - for session/agent lifecycle events
- Exposes:
  - POST /api/v1/tasks - start a task
  - GET  /api/v1/tasks/{id}/events - SSE stream (legacy)
  - WS   /api/ws - WebSocket for live dashboard
  - POST /api/v1/tasks/{id}/stop - interrupt task
"""

__version__ = "0.1.0"
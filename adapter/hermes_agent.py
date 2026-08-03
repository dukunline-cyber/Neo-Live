"""
Hermes Agent Adapter — direct programmatic integration.

This module wraps Hermes' AIAgent (the same class api_server.py uses) to run
tasks and emit live events without needing the API server enabled.

Thin adapter: we import run_agent.AIAgent and call run_conversation() with
callback hooks. No core modification.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

# Path to Hermes source
HERMES_SRC = os.getenv("HERMES_SRC", "/home/ubuntu/.hermes/hermes-agent")


class HermesAgentAdapter:
    """Direct adapter around Hermes AIAgent."""
    
    def __init__(self):
        self._agent_class = None
        self._load_agent()
    
    def _load_agent(self):
        """Import AIAgent from Hermes source tree."""
        import sys
        if HERMES_SRC not in sys.path:
            sys.path.insert(0, HERMES_SRC)
        
        # Ensure Hermes bootstrap / env
        try:
            import hermes_bootstrap  # noqa
        except ImportError:
            pass
        
        from run_agent import AIAgent
        self._agent_class = AIAgent
        logger.info("HermesAgentAdapter: AIAgent loaded from %s", HERMES_SRC)
    
    def run_task_sync(
        self,
        session_id: str,
        user_message: str,
        system_prompt: Optional[str] = None,
        stream_delta_callback: Optional[Callable] = None,
        tool_progress_callback: Optional[Callable] = None,
        model: Optional[str] = None,
        provider: Optional[str] = None,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Run a task synchronously and return the result dict.
        
        This is the synchronous entry point called from run_in_executor.
        """
        # Load Hermes config for defaults
        try:
            from hermes_cli.config import load_config
            cfg = load_config() or {}
        except Exception:
            cfg = {}

        model_cfg = cfg.get("model", {}) or {}
        providers_cfg = cfg.get("providers", {}) or {}

        # Hermes Live override (env) — lets operator route Live through 9router etc.
        live_model = os.getenv("HERMES_LIVE_MODEL")
        live_provider = os.getenv("HERMES_LIVE_PROVIDER")

        # Resolve model/provider/base_url from args or config
        resolved_model = model or live_model or model_cfg.get("default", "")
        resolved_provider = provider or live_provider or model_cfg.get("provider", "")

        # Find base_url for the provider
        resolved_base_url = base_url
        if not resolved_base_url:
            prov_cfg = providers_cfg.get(resolved_provider, {})
            if isinstance(prov_cfg, dict):
                resolved_base_url = prov_cfg.get("base_url")
            # Fallback: check any provider with matching name
            if not resolved_base_url:
                for pname, pc in providers_cfg.items():
                    if isinstance(pc, dict) and pc.get("name", "").lower() == resolved_provider.lower():
                        resolved_base_url = pc.get("base_url")
                        break

        resolved_api_key = api_key
        if not resolved_api_key:
            prov_cfg = providers_cfg.get(resolved_provider, {})
            if isinstance(prov_cfg, dict):
                resolved_api_key = prov_cfg.get("api_key")

        kwargs: Dict[str, Any] = {
            "session_id": session_id,
            "model": resolved_model,
            "provider": resolved_provider,
        }
        if resolved_base_url:
            kwargs["base_url"] = resolved_base_url
        if resolved_api_key:
            kwargs["api_key"] = resolved_api_key
        if system_prompt:
            kwargs["ephemeral_system_prompt"] = system_prompt
        if stream_delta_callback:
            kwargs["stream_delta_callback"] = stream_delta_callback
        if tool_progress_callback:
            kwargs["tool_progress_callback"] = tool_progress_callback

        agent = self._agent_class(**kwargs)
        result = agent.run_conversation(
            user_message=user_message,
            task_id=session_id,
        )
        return result if isinstance(result, dict) else {"final_response": str(result)}

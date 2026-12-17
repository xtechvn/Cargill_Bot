"""Ghép graph LangGraph + runtime tiện ích."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langgraph.graph import END, StateGraph
from langgraph.types import Command

from cuong_agent.config import Settings, load_mcp_servers, resolve_mcp_config_path
from cuong_agent.graph.nodes import GraphNodes, route_after_model
from cuong_agent.graph.state import AgentState
from cuong_agent.llm import build_chat_model
from cuong_agent.mcp.client import load_mcp_tools
from cuong_agent.mcp.registry import ToolRegistry
from cuong_agent.modes import ChatMode, system_prompt_for_mode, tools_for_mode
from cuong_agent.persistence.audit import AuditLogger
from cuong_agent.persistence.checkpointer import build_memory_checkpointer, open_checkpointer
from cuong_agent.unanswered.store import UnansweredStore


def build_agent_graph(
    model: BaseChatModel,
    registry: ToolRegistry,
    audit: AuditLogger,
    checkpointer: Any,
    *,
    system_prompt: str | None = None,
    chat_mode: ChatMode = ChatMode.STAFF,
    unanswered_store: UnansweredStore | None = None,
    timezone: str = "Asia/Ho_Chi_Minh",
    history_max_messages: int = 20,
) -> Any:
    nodes = GraphNodes(
        model,
        registry,
        audit,
        system_prompt=system_prompt,
        chat_mode=chat_mode,
        unanswered_store=unanswered_store,
        timezone=timezone,
        history_max_messages=history_max_messages,
    )
    graph = StateGraph(AgentState)
    graph.add_node("agent", nodes.call_model)
    graph.add_node("tools", nodes.run_tools)
    graph.set_entry_point("agent")
    graph.add_conditional_edges("agent", route_after_model, {"tools": "tools", "__end__": END})
    graph.add_edge("tools", "agent")
    return graph.compile(checkpointer=checkpointer)


@dataclass
class AgentRuntime:
    graph: Any
    registry: ToolRegistry
    audit: AuditLogger
    settings: Settings
    chat_mode: ChatMode
    unanswered_store: UnansweredStore | None = None

    async def chat(
        self,
        message: str,
        *,
        thread_id: str,
        auto_approve: bool = False,
        actor: str = "user",
        timeout_s: float | None = None,
    ) -> dict[str, Any]:
        config = {"configurable": {"thread_id": thread_id}}
        coro = self.graph.ainvoke(
            {
                "messages": [HumanMessage(content=message)],
                "auto_approve": auto_approve,
                "thread_actor": actor,
                "phase": "idle",
            },
            config=config,
        )
        limit = self.settings.chat_timeout_s if timeout_s is None else timeout_s
        try:
            # asyncio.timeout: TimeoutError từ LLM vẫn propagate (khác wait_for)
            async with asyncio.timeout(limit):
                result: dict[str, Any] = await coro
        except TimeoutError as exc:
            if "LLM" in str(exc) or "llm" in str(exc).lower():
                raise
            raise TimeoutError(f"CHAT_TIMEOUT: vượt {limit}s khi xử lý hội thoại") from exc
        return result

    async def resume_approval(
        self,
        *,
        thread_id: str,
        decisions: list[dict[str, Any]],
        auto_approve: bool = False,
        timeout_s: float | None = None,
    ) -> dict[str, Any]:
        del auto_approve
        config = {"configurable": {"thread_id": thread_id}}
        coro = self.graph.ainvoke(
            Command(resume={"decisions": decisions}),
            config=config,
        )
        limit = self.settings.chat_timeout_s if timeout_s is None else timeout_s
        try:
            async with asyncio.timeout(limit):
                result: dict[str, Any] = await coro
        except TimeoutError as exc:
            if "LLM" in str(exc) or "llm" in str(exc).lower():
                raise
            raise TimeoutError(f"CHAT_TIMEOUT: vượt {limit}s khi resume duyệt") from exc
        return result

    async def aget_state(self, thread_id: str) -> Any:
        return await self.graph.aget_state({"configurable": {"thread_id": thread_id}})

    def get_state(self, thread_id: str) -> Any:
        """Sync helper - chỉ dùng với MemorySaver (tests). AsyncSqlite → aget_state."""
        return self.graph.get_state({"configurable": {"thread_id": thread_id}})


async def create_runtime(
    settings: Settings | None = None,
    *,
    model: BaseChatModel | None = None,
    registry: ToolRegistry | None = None,
    checkpointer: Any | None = None,
    audit_path: Path | None = None,
    use_memory_checkpointer: bool = False,
) -> AgentRuntime:
    cfg = settings or Settings()
    mode = ChatMode(cfg.chat_mode)
    allowed = tools_for_mode(mode, enable_write_tools=cfg.enable_write_tools)

    if registry is None:
        bundle = await load_mcp_tools(
            load_mcp_servers(resolve_mcp_config_path(cfg)),
            chat_mode=mode.value,
            enable_write_tools=cfg.enable_write_tools,
        )
        registry = bundle.registry
    registry = registry.filter_names(allowed)

    chat_model = model or build_chat_model(cfg)
    audit = AuditLogger(audit_path or cfg.audit_log_path)
    unanswered = UnansweredStore(cfg.unanswered_db)
    cp = checkpointer
    if cp is None:
        # Serve path phải truyền open_checkpointer(); fallback memory tránh sync SqliteSaver.
        del use_memory_checkpointer  # flag giữ API; luôn memory khi thiếu cp
        cp = build_memory_checkpointer()
    graph = build_agent_graph(
        chat_model,
        registry,
        audit,
        cp,
        system_prompt=system_prompt_for_mode(mode),
        chat_mode=mode,
        unanswered_store=unanswered,
        timezone=cfg.business_timezone,
        history_max_messages=cfg.chat_history_max_messages,
    )
    return AgentRuntime(
        graph=graph,
        registry=registry,
        audit=audit,
        settings=cfg,
        chat_mode=mode,
        unanswered_store=unanswered,
    )


# re-export for CLI
__all__ = [
    "AgentRuntime",
    "build_agent_graph",
    "create_runtime",
    "open_checkpointer",
]

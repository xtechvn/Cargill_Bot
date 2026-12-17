"""Fake/scripted LLM — deterministic, không mạng."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator
from typing import Any

from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import Field, PrivateAttr


class ScriptedChatModel(BaseChatModel):
    """
    Trả lời theo kịch bản tuần tự.

    Mỗi phần tử script:
      - str → AIMessage(content=str)
      - dict với tool_calls → AIMessage kèm tool_calls
      - callable(messages) → AIMessage
      - AIMessage (kể cả content list-of-blocks)
    """

    scripts: list[Any] = Field(default_factory=list)
    stream_tokens: bool = True
    stream_delay_s: float = 0.0
    # When set, split streamed content at these substrings (keeps delimiter on right chunk)
    stream_split_markers: list[str] = Field(default_factory=list)
    _cursor: int = PrivateAttr(default=0)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Any, **kwargs: Any) -> ScriptedChatModel:
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        del run_manager, stop, kwargs
        msg = self._next(messages)
        return ChatResult(generations=[ChatGeneration(message=msg)])

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        del run_manager
        return self._generate(messages, stop=stop, **kwargs)

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        del stop, run_manager, kwargs
        msg = self._next(messages)
        yield from self._chunks_for(msg)

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        del stop, run_manager, kwargs
        msg = self._next(messages)
        for chunk in self._chunks_for(msg):
            if self.stream_delay_s:
                await asyncio.sleep(self.stream_delay_s)
            yield chunk

    def _chunks_for(self, msg: AIMessage) -> Iterator[ChatGenerationChunk]:
        if msg.tool_calls:
            yield ChatGenerationChunk(
                message=AIMessageChunk(
                    content=msg.content if isinstance(msg.content, str) else "",
                    tool_calls=msg.tool_calls,
                )
            )
            return
        content = msg.content
        if not self.stream_tokens or not isinstance(content, str) or not content:
            yield ChatGenerationChunk(message=AIMessageChunk(content=content))
            return
        if self.stream_split_markers:
            parts = [content]
            for marker in self.stream_split_markers:
                next_parts: list[str] = []
                for part in parts:
                    if marker in part and part:
                        idx = part.find(marker)
                        if idx > 0:
                            next_parts.append(part[:idx])
                        next_parts.append(part[idx:])
                    else:
                        next_parts.append(part)
                parts = [p for p in next_parts if p]
            for piece in parts:
                yield ChatGenerationChunk(message=AIMessageChunk(content=piece))
            return
        step = max(1, min(12, len(content) // 4 or 1))
        for i in range(0, len(content), step):
            yield ChatGenerationChunk(message=AIMessageChunk(content=content[i : i + step]))

    def _next(self, messages: list[BaseMessage]) -> AIMessage:
        if self._cursor >= len(self.scripts):
            return AIMessage(content="(script hết — không còn phản hồi)")
        item = self.scripts[self._cursor]
        self._cursor += 1
        if callable(item):
            result = item(messages)
            if isinstance(result, AIMessage):
                return result
            return AIMessage(content=str(result))
        if isinstance(item, AIMessage):
            return item
        if isinstance(item, str):
            return AIMessage(content=item)
        if isinstance(item, dict):
            return AIMessage(
                content=item.get("content", ""),
                tool_calls=item.get("tool_calls", []),
            )
        return AIMessage(content=str(item))


def tool_call(name: str, args: dict[str, Any], call_id: str = "call_1") -> dict[str, Any]:
    return {
        "content": "",
        "tool_calls": [{"name": name, "args": args, "id": call_id, "type": "tool_call"}],
    }

"""Dialogue-model client for the mental health conversation agent."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import aclosing
from contextvars import ContextVar
from copy import deepcopy
from typing import Any

import httpx
from loguru import logger
from openai import APIConnectionError, APIError, APITimeoutError, NOT_GIVEN, NotGiven

from ..agent.stateless_llm.openai_compatible_llm import AsyncLLM
from ..agent.stateless_llm.stateless_llm_interface import StatelessLLMInterface
from .route_metrics import RouteMetrics

CLOUD_CONSENT_CTX: ContextVar[bool] = ContextVar("xinji_allow_cloud", default=False)
DIALOGUE_FALLBACK_CTX: ContextVar[bool] = ContextVar(
    "xinji_dialogue_fallback", default=False
)
_LOCAL_GATES: dict[tuple[int, str, int], asyncio.Semaphore] = {}
_ROUTE_METRICS = RouteMetrics("local_orpo", "fallback_deepseek", "local_busy_declined_cloud")


def get_dialogue_route_metrics() -> dict:
    return _ROUTE_METRICS.snapshot()


def reset_local_gates() -> None:
    """Clear process-wide local dialogue semaphore registry (primarily for tests)."""
    _LOCAL_GATES.clear()


class DialogueClient(StatelessLLMInterface):
    """Call the fine-tuned dialogue model with optional local concurrency cap and cloud fallback."""

    def __init__(
        self,
        *,
        model: str,
        base_url: str,
        llm_api_key: str,
        organization_id: str | None = None,
        project_id: str | None = None,
        temperature: float = 0.7,
        fallback: dict | None = None,
        probe_timeout_seconds: float = 1.5,
        max_local_concurrency: int = 1,
    ) -> None:
        if not base_url.strip():
            raise ValueError("Mental health dialogue base_url must not be empty")
        if not model.strip():
            raise ValueError("Mental health dialogue model must not be empty")

        self.model = model
        self.base_url = base_url
        self.probe_timeout_seconds = float(probe_timeout_seconds)
        self.max_local_concurrency = max(1, int(max_local_concurrency))
        self._normalized_base_url = self.base_url.strip().rstrip("/")
        self.last_route = "local"
        self._client = AsyncLLM(
            model=model,
            base_url=base_url,
            llm_api_key=llm_api_key,
            organization_id=organization_id,
            project_id=project_id,
            temperature=temperature,
            raise_errors=True,
        )
        self._fallback_client: AsyncLLM | None = None
        if fallback:
            self._fallback_client = AsyncLLM(
                model=fallback["model"],
                base_url=fallback["base_url"],
                llm_api_key=fallback["llm_api_key"],
                organization_id=fallback.get("organization_id"),
                project_id=fallback.get("project_id"),
                temperature=fallback.get("temperature", temperature),
                raise_errors=True,
            )

    def _get_local_gate(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        key = (id(loop), self._normalized_base_url, self.max_local_concurrency)
        gate = _LOCAL_GATES.get(key)
        if gate is None:
            gate = asyncio.Semaphore(self.max_local_concurrency)
            _LOCAL_GATES[key] = gate
        return gate

    @property
    def has_fallback(self) -> bool:
        return self._fallback_client is not None

    @staticmethod
    def _acquire_local_slot_nowait(gate: asyncio.Semaphore) -> bool:
        if gate.locked():
            return False
        # Safe in single-threaded asyncio event loop: no await between check and acquire.
        gate._value -= 1  # noqa: SLF001
        return True

    @staticmethod
    def _release_local_slot(gate: asyncio.Semaphore) -> None:
        gate.release()

    async def chat_completion(
        self,
        messages: list[dict[str, Any]],
        system: str | None = None,
        tools: list[dict[str, Any]] | NotGiven = NOT_GIVEN,
    ) -> AsyncIterator[str]:
        """Stream dialogue chunks; fall back only before any chunk has been emitted."""
        DIALOGUE_FALLBACK_CTX.set(False)
        normalized = self._merge_adjacent_turns(messages)
        allow_cloud = CLOUD_CONSENT_CTX.get()
        gate = self._get_local_gate()
        slot_acquired = self._acquire_local_slot_nowait(gate)

        if not slot_acquired:
            if self._fallback_client is not None and allow_cloud:
                DIALOGUE_FALLBACK_CTX.set(True)
                self.last_route = "fallback_deepseek"
                _ROUTE_METRICS.record(self.last_route)
                logger.info("Local dialogue slot busy; routing turn to cloud fallback")
                async with aclosing(
                    self._fallback_client.chat_completion(normalized, system, tools)
                ) as stream:
                    async for chunk in stream:
                        yield chunk
                return
            if not allow_cloud:
                self.last_route = "local_busy_declined_cloud"
                _ROUTE_METRICS.record(self.last_route)
                yield (
                    "本地对话服务当前较忙，因你未授权云端处理，本轮未发送至外部服务。"
                    "你可以稍后重试，也可以在「我的心迹 → 数据与隐私」开启云端兜底后重试。"
                )
                return
            # No cloud fallback configured: wait for local slot
            await gate.acquire()
            slot_acquired = True

        first_emitted = False
        try:
            self.last_route = "local_orpo"
            _ROUTE_METRICS.record(self.last_route)
            async with aclosing(
                self._client.chat_completion(normalized, system, tools)
            ) as stream:
                iterator = stream.__aiter__()
                try:
                    first_chunk = await asyncio.wait_for(
                        iterator.__anext__(),
                        timeout=self.probe_timeout_seconds
                        if self._fallback_client is not None
                        else None,
                    )
                    first_emitted = True
                    yield first_chunk
                except StopAsyncIteration:
                    return
                async for chunk in iterator:
                    first_emitted = True
                    yield chunk
            return
        except (
            APIConnectionError,
            APITimeoutError,
            APIError,
            httpx.HTTPError,
            OSError,
            asyncio.TimeoutError,
            RuntimeError,
        ) as exc:
            if first_emitted:
                # Never re-query fallback after partial output has already started.
                logger.warning(
                    "Local dialogue interrupted after first chunk ({}); not retrying fallback",
                    type(exc).__name__,
                )
                raise
            if self._fallback_client is not None and allow_cloud:
                DIALOGUE_FALLBACK_CTX.set(True)
                self.last_route = "fallback_deepseek"
                _ROUTE_METRICS.record(self.last_route)
                logger.warning(
                    "Local dialogue unavailable before first chunk ({}); switching to cloud fallback",
                    type(exc).__name__,
                )
            elif not allow_cloud:
                self.last_route = "local_busy_declined_cloud"
                _ROUTE_METRICS.record(self.last_route)
                yield (
                    "本地对话服务暂未连接，因你未授权云端处理，本轮未发送至外部服务。"
                    "你可以稍后重试，也可以在「我的心迹 → 数据与隐私」开启云端兜底后重试。"
                )
                return
            else:
                raise
        finally:
            if slot_acquired:
                self._release_local_slot(gate)

        async with aclosing(
            self._fallback_client.chat_completion(normalized, system, tools)
        ) as stream:
            async for chunk in stream:
                yield chunk

    @staticmethod
    def _merge_adjacent_turns(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        result = []
        for message in deepcopy(messages):
            if (
                result
                and message["role"] in {"user", "assistant"}
                and result[-1]["role"] == message["role"]
            ):
                previous = result[-1]["content"]
                current = message["content"]
                if isinstance(previous, str) and isinstance(current, str):
                    result[-1]["content"] = previous + "\n\n" + current
                else:

                    def parts(value):
                        return (
                            [{"type": "text", "text": value}]
                            if isinstance(value, str)
                            else value
                        )

                    result[-1]["content"] = parts(previous) + parts(current)
            else:
                result.append(message)
        return result

"""Conversation agent backed by the fine-tuned mental health dialogue model."""

from collections.abc import AsyncIterator
from asyncio import to_thread
from contextlib import aclosing
from dataclasses import asdict, replace
from pathlib import Path
from statistics import median
from typing import Literal
import re
import sqlite3
from uuid import uuid4

from loguru import logger

from ...config_manager import TTSPreprocessorConfig
from ...mental_health.dialogue_client import CLOUD_CONSENT_CTX, DialogueClient
from ...mental_health.clarification import (
    apply_bounded_multimodal_nudge,
    clarification_guidance,
    detect_focus_with_semantic_fallback,
    repair_clarification,
    voice_check_in,
    voice_check_in_reply,
)
from ...mental_health.adaptive_policy import SupportActorCritic, apply_support_policy
from ...mental_health.crisis_resources import crisis_resources_payload
from ...mental_health.streaming_output import delta_text, safety_units
from ...utils.sentence_divider import SentenceDivider, SentenceWithTags
from ...mental_health.llm_estimator import resolve_estimated_intent
from ...mental_health.onnx_estimator import OnnxStateIntentEstimator
from ...mental_health.intent_estimator import IntentEstimator, format_intent_context
from ...mental_health.decision_coordinator import (
    coordinate_decision,
    record_output_override,
)
from ...mental_health.context_signals import (
    protocol_boundary,
    protocol_redirect,
    sanitize_model_messages,
)
from ...mental_health.context_safety import ContextSafetyGuard
from ...mental_health.decision_client import (
    constrain_expression,
    format_decision_context,
)
from ...mental_health.interfaces import (
    DecisionClient,
    PsychologicalMemoryService,
    PsychologicalStateEstimator,
    SafetyGuard,
)
from ...mental_health.memory_service import format_memory_context
from ...mental_health.companion_store import companion_for, utc_now
from ...mental_health.long_term import trend_for_model
from ...mental_health.support_controls import MODES, resolve_support_intent
from ...mental_health.schemas import (
    DecisionCapabilities,
    DecisionContext,
    DecisionResult,
    DecisionTrace,
    SafetyAction,
    StrategyDecision,
    CoordinationTrace,
    AgentProposal,
    VoiceDecision,
)
from ..input_types import BatchInput, TextSource
from ..output_types import Actions
from ..transformers import (
    display_processor,
    tts_filter,
)
from .basic_memory_agent import BasicMemoryAgent


class MentalHealthAgent(BasicMemoryAgent):
    """Mental health Agent with mandatory safety and state-memory gates.

    The class has its own dialogue boundary while reusing the mature streaming,
    interruption, ordinary chat-memory, SentenceOutput, TTS, and Live2D behavior
    of ``BasicMemoryAgent``.
    """

    def __init__(
        self,
        dialogue_client: DialogueClient,
        decision_client: DecisionClient,
        safety_guard: SafetyGuard,
        state_estimator: PsychologicalStateEstimator,
        memory_service: PsychologicalMemoryService,
        system: str,
        live2d_model,
        tts_preprocessor_config: TTSPreprocessorConfig | None = None,
        faster_first_response: bool = True,
        segment_method: str = "pysbd",
        interrupt_method: Literal["system", "user"] = "user",
        expression_enabled: bool = True,
        supported_voice_controls: frozenset[str] = frozenset(),
        behavior_frontend_enabled: bool = False,
        decision_protocol_version: Literal[1, 2] = 2,
        streaming_output: bool = True,
        multimodal_nudge_enabled: bool = False,
        clarification_semantic_fallback: bool = False,
    ) -> None:
        self._safety_guard = safety_guard
        self._streaming_output = streaming_output
        self._multimodal_nudge_enabled = bool(multimodal_nudge_enabled)
        self._clarification_semantic_fallback = bool(clarification_semantic_fallback)
        self._decision_client = decision_client
        self._state_estimator = state_estimator
        self._psychological_memory = memory_service
        self.companion = companion_for(self)
        self.support_mode = None
        self.runtime_summary: dict = {}
        self._last_product_turn = None
        self._consumed_feedback = None
        self._psychological_memory_scope = f"session:{uuid4().hex}"
        self._intent_estimator = IntentEstimator()
        self._interaction_session = {"intent": None, "strategy": None}

        self._decision_protocol_version = decision_protocol_version
        self._expression_enabled = expression_enabled
        self._decision_capabilities = DecisionCapabilities(
            expressions=list(live2d_model.emo_map)
        )
        capabilities = getattr(live2d_model, "decision_capabilities", {})
        if behavior_frontend_enabled:
            self._decision_capabilities.motions = capabilities.get("motions", ["still"])
            self._decision_capabilities.gazes = capabilities.get("gazes", [])
            for field, values in (
                ("motion", self._decision_capabilities.motions),
                ("gaze", self._decision_capabilities.gazes),
            ):
                if values:
                    name = f"behavior.{field}"
                    self._decision_capabilities.applied_controls.append(name)
                    self._decision_capabilities.metadata_only_controls.remove(name)
        for control in ("speed", "style", "energy"):
            if control in supported_voice_controls:
                name = f"voice.{control}"
                self._decision_capabilities.applied_controls.append(name)
                self._decision_capabilities.metadata_only_controls.remove(name)
        if not expression_enabled:
            self._decision_capabilities.applied_controls = []
        super().__init__(
            llm=dialogue_client,
            system=system,
            live2d_model=live2d_model,
            tts_preprocessor_config=tts_preprocessor_config,
            faster_first_response=faster_first_response,
            segment_method=segment_method,
            use_mcpp=False,
            interrupt_method=interrupt_method,
        )

    async def close(self):
        if hasattr(self._safety_guard, "aclose"):
            await self._safety_guard.aclose()
        if hasattr(self._state_estimator, "aclose"):
            await self._state_estimator.aclose()

    def reuse_onnx_estimator(
        self, model_dir: str, quantized: bool
    ) -> OnnxStateIntentEstimator | None:
        estimator = self._state_estimator
        if (
            isinstance(estimator, OnnxStateIntentEstimator)
            and estimator.is_ready
            and estimator.model_dir == Path(model_dir)
            and estimator.quantized == quantized
        ):
            return estimator.for_connection()
        return None

    def set_support_mode(self, mode):
        if mode is not None and mode not in MODES:
            raise ValueError("Unknown support preference")
        self.support_mode = mode
        self._interaction_session["intent"] = None
        self._interaction_session.pop("clarification_focus", None)

    def _pending_feedback(self):
        if not self.companion or not self._last_product_turn:
            return "unspecified"
        turn = self.companion.get("turn", self._last_product_turn)
        if not turn or turn.get("scope") != self._psychological_memory_scope:
            return "unspecified"
        marker = turn.get("feedback_updated_at")
        if marker and marker != self._consumed_feedback:
            self._consumed_feedback = marker
            return turn.get("feedback", "unspecified")
        return "unspecified"

    def _record_product_turn(
        self,
        input_data,
        record_id,
        state,
        decision,
        trend=None,
        *,
        scope=None,
        generation="completed",
        previous_turn_id=None,
        recalled_episodes=None,
    ):
        metadata = input_data.metadata or {}
        turn_id = metadata.get("companion_turn_id")
        if not self.companion or not turn_id:
            return
        existing = self.companion.get("turn", turn_id)
        invalidated = bool((existing or {}).get("history_invalidated"))
        fields = {
            "id": turn_id,
            "policy_version": 1,
            **({"acoustic": asdict(input_data.acoustic)} if input_data.acoustic else {}),
            "previous_turn_id": previous_turn_id,
            "timestamp": utc_now(),
            "record_id": record_id,
            "scope": scope or self._psychological_memory_scope,
            "synthetic": bool(metadata.get("synthetic_demo", False)),
            "intent": state.interaction_intent.model_dump(mode="json"),
            "history_context": trend_for_model(trend.model_dump(mode="json"))
            if trend and not invalidated
            else None,
            "history_invalidated": invalidated,
            "trace": state.decision_trace.model_dump(mode="json"),
            "state_estimate": {
                "risk_level": state.risk_level.value,
                "estimator_source": state.estimator_source,
                "observed_dimensions": list(state.observed_dimensions),
                "emotion": {
                    key: value if key in state.observed_dimensions else None
                    for key, value in state.emotion.model_dump().items()
                },
                "fallback_reason": state.estimator_fallback_reason,
            },
            "final_strategy": decision.strategy.primary,
            "requested_expression": decision.behavior.model_dump(mode="json"),
            "requested_voice": decision.voice.model_dump(mode="json"),
            "support_mode": self.support_mode,
            "generation": generation,
            "recalled_episodes": [
                {
                    "id": ep["id"],
                    "scene": ep.get("scene"),
                    "event_summary": ep.get("event_summary"),
                    "user_quote": ep.get("user_quote"),
                    "coping_method": ep.get("coping_method"),
                    "score_diff": ep.get("score_diff"),
                    "relevance": ep.get("relevance"),
                    "provenance": ep.get("provenance"),
                }
                for ep in (recalled_episodes or [])
            ],
            "runtime": {
                "onnx_loaded": getattr(self._state_estimator, "is_ready", None),
                "estimator_latency_ms": getattr(
                    self._state_estimator, "last_latency_ms", None
                ),
                "safety_l2_status": (
                    "disabled"
                    if state.safety_layer is None
                    else (
                        state.safety_layer.fallback_reason
                        if state.safety_layer.status == "fallback"
                        and state.safety_layer.fallback_reason
                        else state.safety_layer.status
                    )
                ),
                "llm_route": getattr(self._llm, "last_route", "local"),
            },
        }
        if existing is None:
            self.companion.put(
                "turn",
                turn_id,
                {
                    **fields,
                    "feedback": "unspecified",
                    "playback": "unconfirmed",
                    "sent_segments": [],
                },
            )
        else:
            # Audio receipts and feedback can now arrive before generation finishes.
            self.companion.update_turn(turn_id, **fields)
        if fields["scope"] == self._psychological_memory_scope:
            self._last_product_turn = turn_id

    def set_memory_from_history(
        self, conf_uid: str, history_uid: str, user_id: str | None = None
    ) -> None:
        """Load chat history and select a separate psychological-memory scope."""
        super().set_memory_from_history(conf_uid, history_uid, user_id=user_id)
        self._psychological_memory_scope = f"{conf_uid}:{history_uid}"
        self._interaction_session = {"intent": None, "strategy": None}
        self.support_mode = None
        self.runtime_summary: dict = {}
        self._last_product_turn = None
        self._consumed_feedback = None

    async def _load_recent_state(self, scope: str):
        try:
            return await self._psychological_memory.retrieve_recent(scope)
        except (OSError, ValueError, sqlite3.Error) as error:
            logger.error(
                "Failed to read psychological state memory ({})", type(error).__name__
            )
            return []

    async def _store_state(self, scope: str, state) -> None:
        if state.decision_trace is not None and state.safety_layer is not None:
            state.decision_trace.safety_layer = state.safety_layer.model_copy(deep=True)
        try:
            return await self._psychological_memory.append(scope, state)
        except (OSError, ValueError, sqlite3.Error) as error:
            logger.error(
                "Failed to store psychological state memory ({})", type(error).__name__
            )

    def _remember_interaction(
        self, scope, session, intent, strategy, safety=None, focus=None
    ):
        # Tracks completed safe generation, not browser playback or user satisfaction.
        if (
            session is self._interaction_session
            and scope == self._psychological_memory_scope
        ):
            session["intent"] = None if strategy == "close_supportively" else intent
            session["strategy"] = strategy
            session["clarification_focus"] = focus
            if safety is not None:
                session["safety"] = safety.model_copy(deep=True)

    def _chat_function_factory(self):
        """Create a pipeline with non-optional safety gates around generation."""

        async def chat_with_safety(
            input_data: BatchInput,
            decision_holder: dict[str, DecisionResult],
            emitted: list[str],
        ) -> AsyncIterator[SentenceWithTags]:
            divider = SentenceDivider(
                self._faster_first_response, self._segment_method, ["think"]
            )
            self.reset_interrupt()
            self.prompt_mode_flag = False
            scope = self._psychological_memory_scope
            session = self._interaction_session
            previous_focus = session.pop("clarification_focus", None)
            previous_turn_id = self._last_product_turn

            user_text = self._to_text_prompt(input_data)

            # Mandatory pre-generation gate.
            if hasattr(self._safety_guard, "check_input_with_context"):
                pre_check = await self._safety_guard.check_input_with_context(
                    user_text, session.get("safety")
                )
            else:
                pre_check = await self._safety_guard.check_input(user_text)
            boundary = protocol_boundary(user_text)
            intent_text = "\n".join(
                item.content
                for item in input_data.texts
                if item.source == TextSource.INPUT
            )
            current_state = await self._state_estimator.estimate(intent_text, pre_check)
            current_state.safety_layer = pre_check.safety_layer
            intent = self._intent_estimator.estimate(intent_text, session["intent"])
            if (
                self.companion
                and previous_turn_id
                and session is self._interaction_session
                and intent.feedback_source == "current_turn"
                and not boundary.detected
                and pre_check.action == SafetyAction.ALLOW
            ):
                previous = self.companion.get("turn", previous_turn_id)
                if (
                    previous
                    and previous.get("scope") == scope
                    and previous.get("generation") == "completed"
                    and (
                        bool(previous.get("synthetic"))
                        == bool((input_data.metadata or {}).get("synthetic_demo"))
                    )
                ):
                    self.companion.update_turn(
                        previous_turn_id,
                        feedback=intent.feedback,
                        feedback_updated_at=utc_now(),
                    )
            intent = resolve_estimated_intent(intent, current_state.interaction_intent)
            intent, selected_mode = resolve_support_intent(
                intent, self.support_mode, self._pending_feedback()
            )
            if session is self._interaction_session:
                self.support_mode = selected_mode
            current_state.interaction_intent = intent

            if (
                pre_check.action
                in {SafetyAction.ESCALATE, SafetyAction.BLOCK, SafetyAction.REWRITE}
                or pre_check.safe_response
            ):
                primary = (
                    "crisis_support"
                    if pre_check.action == SafetyAction.ESCALATE
                    else "supportive_listening"
                )
                decision_holder["value"] = DecisionResult(
                    strategy=StrategyDecision(primary=primary),
                    voice=VoiceDecision(style="steady", speed=0.85, energy=0.75)
                    if pre_check.action == SafetyAction.ESCALATE
                    else VoiceDecision(),
                )
                response = pre_check.safe_response or (
                    "你的安全非常重要。请立即联系当地急救服务或可信任的人。"
                    if pre_check.action == SafetyAction.ESCALATE
                    else "我在听。我们可以先聊聊你此刻最需要的支持。"
                )
                current_state.decision_trace = DecisionTrace(
                    source="safety_gate",
                    protocol_version=self._decision_protocol_version,
                    coordination=CoordinationTrace(
                        proposed_strategy=primary,
                        final_strategy=primary,
                        previous_strategy=session["strategy"],
                        reason_codes=["safety_priority"],
                        winner_role="safety",
                        proposals=[
                            AgentProposal(
                                role="safety",
                                suggested_strategy=primary,
                                evidence_codes=[
                                    "safety_priority"
                                    if pre_check.action == SafetyAction.ESCALATE
                                    else "input_boundary_response"
                                ],
                                confidence="high",
                            )
                        ],
                    ),
                )
                current_state.interaction_strategy = primary
                self._add_message(response, "assistant")
                record_id = await self._store_state(scope, current_state)
                self._record_product_turn(
                    input_data,
                    record_id,
                    current_state,
                    decision_holder["value"],
                    scope=scope,
                    previous_turn_id=previous_turn_id,
                )
                self._remember_interaction(scope, session, intent, primary, pre_check)
                async for sentence in divider.split_complete(response):
                    yield sentence
                return

            messages = self._to_messages(input_data)
            if isinstance(self._llm, DialogueClient) and self._llm.has_fallback:
                # Older saved sessions can still contain raw crisis turns. Screen
                # historical user messages locally before putting them on either route.
                history_guard = ContextSafetyGuard()
                previous = None
                safe_messages = []
                for message in messages:
                    content = message["content"]
                    if message["role"] == "user" and isinstance(content, str):
                        previous = await history_guard.check_input_with_context(
                            content, previous
                        )
                        if previous.action == SafetyAction.ESCALATE:
                            continue
                    safe_messages.append(message)
                messages = safe_messages

            recent_states = await self._load_recent_state(scope)
            trend = None
            if hasattr(self._psychological_memory, "retrieve_trend"):
                try:
                    trend = await self._psychological_memory.retrieve_trend()
                except (OSError, ValueError, sqlite3.Error) as error:
                    logger.warning(
                        "Long-term summary unavailable ({})", type(error).__name__
                    )
            recalled_episodes = []
            if self.companion and pre_check.action == SafetyAction.ALLOW and not boundary.detected:
                try:
                    recalled_episodes = await to_thread(
                        self.companion.retrieve_relevant_episodes,
                        intent_text,
                        current_state.observed_dimensions,
                    )
                except sqlite3.Error as error:
                    logger.warning(
                        "Episodic recall unavailable ({})", type(error).__name__
                    )
            acoustic = input_data.acoustic
            rates = session.get("voice_rates", [])
            if acoustic and acoustic.chinese_chars_per_s and len(rates) >= 3:
                acoustic = replace(
                    acoustic,
                    rate_ratio=round(acoustic.chinese_chars_per_s / median(rates), 3),
                )
                input_data.acoustic = acoustic
            visual_cue = (input_data.metadata or {}).get("visual_cue")
            focus = detect_focus_with_semantic_fallback(
                intent_text,
                previous_focus,
                enable_semantic=self._clarification_semantic_fallback,
            )
            if (
                focus is None
                and previous_focus != "voice_check_in"
                and voice_check_in(intent_text, acoustic, visual_cue=visual_cue)
            ):
                focus = "voice_check_in"
            if (
                self._multimodal_nudge_enabled
                and focus == "voice_check_in"
                and (acoustic is not None or visual_cue is not None)
            ):
                current_state = apply_bounded_multimodal_nudge(
                    current_state, acoustic, visual_cue=visual_cue, enabled=True
                )
            context = DecisionContext(
                user_text=boundary.model_text,
                clarification_focus=focus if not boundary.detected else None,
                protocol_control_detected=boundary.detected,
                current_state=current_state,
                recent_states=recent_states,
                safety=pre_check,
                capabilities=self._decision_capabilities,
                long_term_trend=trend.model_dump() if trend is not None else None,
                interaction_intent=intent,
                previous_strategy=session["strategy"],
            )
            decision = constrain_expression(
                coordinate_decision(
                    await self._decision_client.decide(context), context
                ),
                context,
            )

            def load_policy():
                if self.companion:
                    synthetic = bool((input_data.metadata or {}).get("synthetic_demo"))
                    try:
                        return self.companion.support_policy(synthetic)
                    except sqlite3.Error as error:
                        logger.warning(
                            "Support preferences unavailable ({})", type(error).__name__
                        )
                return SupportActorCritic()

            carried_mode = (
                intent.source == "user_control"
                and session["intent"] is not None
                and session["intent"].primary == intent.primary
            )
            await to_thread(
                apply_support_policy,
                decision,
                context,
                load_policy,
                carried_mode=carried_mode,
            )
            decision.trace.protocol_version = self._decision_protocol_version
            decision_holder["value"] = decision
            current_state.interaction_strategy = decision.strategy.primary
            current_state.decision_trace = decision.trace.model_copy(deep=True)
            self._record_product_turn(
                input_data,
                None,
                current_state,
                decision,
                trend,
                scope=scope,
                generation="pending",
                previous_turn_id=previous_turn_id,
                recalled_episodes=recalled_episodes,
            )

            if context.clarification_focus == "voice_check_in" and (
                "voice_check_in" not in decision.trace.coordination.reason_codes
                or decision.strategy.primary != "reflect_and_clarify"
            ):
                context.clarification_focus = None
            guidance = clarification_guidance(context, decision.strategy.primary)
            focused_turn = bool(guidance and context.clarification_focus)
            contextual_system = (
                f"{self._system}\n\n"
                f"{format_memory_context(current_state, recent_states, trend, recalled_episodes=recalled_episodes)}\n\n"
                f"{format_intent_context(intent, context.previous_strategy)}\n\n"
                f"{format_decision_context(decision)}"
                f"{guidance}"
            )
            if pre_check.action == SafetyAction.SUPPORT:
                contextual_system += (
                    "\nThe current message contains elevated distress language. "
                    "Respond calmly, validate feelings, check immediate safety, and "
                    "encourage appropriate human support without making a diagnosis."
                )

            stream_sentences = (
                self._streaming_output
                and not focused_turn
                and not (boundary.control_only and not input_data.images)
            )
            if stream_sentences:
                contextual_system += (
                    "\nFor spoken dialogue, open with one short, complete sentence in the "
                    "user's language. 中文首句用三到八个字回应对方此刻的感受或诉求，"
                    "随即用句号、问号或感叹号收句。接下来再按本轮策略自然展开。"
                )

            use_voice_reply = (
                focused_turn and context.clarification_focus == "voice_check_in"
            )

            def dialogue_stream():
                eff = (
                    self.companion.effective_consent()
                    if self.companion
                    else {"allow_cloud_processing": False}
                )
                CLOUD_CONSENT_CTX.set(bool(eff["allow_cloud_processing"]))
                return self._llm.chat_completion(
                    sanitize_model_messages(messages), contextual_system
                )

            def safety_override():
                if decision.trace.output_safety_override:
                    return
                decision_holder["value"] = DecisionResult()
                decision.trace.output_safety_override = True
                record_output_override(
                    decision.trace.coordination,
                    decision_holder["value"].strategy.primary,
                    "output_safety_override",
                )
                decision.trace.coordination.reason_codes.append(
                    "output_safety_override"
                )

            def strip_expression_tags(text):
                for expression in self._live2d_model.emo_map:
                    text = re.sub(
                        r"\[" + re.escape(expression) + r"\]", "", text, flags=re.I
                    )
                return text

            async def finish(response, generation):
                current_state.interaction_strategy = decision_holder[
                    "value"
                ].strategy.primary
                current_state.decision_trace = decision.trace.model_copy(deep=True)
                if (
                    scope == self._psychological_memory_scope
                    and not self._interrupt_handled
                ):
                    self._add_message(response, "assistant")
                record_id = await self._store_state(scope, current_state)
                self._record_product_turn(
                    input_data,
                    record_id,
                    current_state,
                    decision_holder["value"],
                    trend,
                    scope=scope,
                    generation=generation,
                    previous_turn_id=previous_turn_id,
                    recalled_episodes=recalled_episodes,
                )
                if generation == "completed":
                    if (
                        acoustic
                        and acoustic.chinese_chars_per_s
                        and session is self._interaction_session
                    ):
                        session["voice_rates"] = (
                            session.get("voice_rates", [])
                            + [acoustic.chinese_chars_per_s]
                        )[-5:]
                    self._remember_interaction(
                        scope,
                        session,
                        intent,
                        current_state.interaction_strategy,
                        pre_check,
                        context.clarification_focus
                        if focused_turn and not decision.trace.output_safety_override
                        else None,
                    )

            # Control-only turns keep the established whole-output safety precedence
            # over the local redirect. Never stream the model's control response.
            if stream_sentences:
                generation = "interrupted"
                blocked = False
                try:
                    async with (
                        aclosing(dialogue_stream()) as token_stream,
                        aclosing(
                            safety_units(token_stream, self._live2d_model.emo_map)
                        ) as units,
                    ):
                        async for unit in units:
                            text = strip_expression_tags(unit)
                            check = await self._safety_guard.check_output(text)
                            if check.action in {
                                SafetyAction.REWRITE,
                                SafetyAction.BLOCK,
                            }:
                                safety_override()
                                text = check.safe_response
                                if not text:
                                    raise ValueError(
                                        "Safety override missing replacement"
                                    )
                            if check.action == SafetyAction.BLOCK:
                                blocked = True
                                decision.trace.coordination.reason_codes.append(
                                    "output_safety_block_midstream"
                                )
                                await token_stream.aclose()
                                # A replacement must be audible even inside a model think tag.
                                divider.reset()
                            async for sentence in divider.split_complete(
                                text, presegmented=True
                            ):
                                yield sentence
                            if blocked:
                                break
                    if emitted:
                        final_check = await self._safety_guard.check_output(
                            "".join(emitted)
                        )
                        decision.trace.late_output_flag = final_check.action in {
                            SafetyAction.BLOCK,
                            SafetyAction.REWRITE,
                        }
                    generation = "completed"
                except Exception:
                    generation = "failed"
                    raise
                finally:
                    if emitted:
                        await finish("".join(emitted), generation)
                return

            if use_voice_reply:
                generated_response = voice_check_in_reply(intent_text)
            else:
                async with aclosing(dialogue_stream()) as token_stream:
                    generated_response = "".join(
                        [delta_text(event) async for event in token_stream]
                    )
            post_check = await self._safety_guard.check_output(generated_response)
            response = post_check.safe_response or generated_response
            if post_check.action in {SafetyAction.BLOCK, SafetyAction.REWRITE}:
                safety_override()
                if focused_turn and not post_check.safe_response:
                    raise ValueError("Safety override missing replacement")
            elif boundary.control_only and not input_data.images:
                # A local product boundary, distinct from harm/diagnosis filtering.
                # Keep the model proposal and source; record who supplied final text.
                response = protocol_redirect(
                    user_text, intent.advice_preference == "declined"
                )
                decision_holder["value"] = DecisionResult()
                record_output_override(
                    decision.trace.coordination,
                    "supportive_listening",
                    "protocol_boundary_response",
                )
                decision.trace.output_policy_override = True
                decision.trace.coordination.reason_codes.append(
                    "protocol_boundary_response"
                )
            elif (
                focused_turn
                and not use_voice_reply
                and post_check.action == SafetyAction.ALLOW
            ):
                original = strip_expression_tags(response)
                response = repair_clarification(
                    original, intent_text, context.clarification_focus
                )
                if response != original:
                    checked = await self._safety_guard.check_output(response)
                    if checked.action in {SafetyAction.BLOCK, SafetyAction.REWRITE}:
                        safety_override()
                        if not checked.safe_response:
                            raise ValueError("Safety override missing replacement")
                    response = checked.safe_response or response
            response = strip_expression_tags(response)
            if focused_turn and self._streaming_output:
                generation = "interrupted"
                try:
                    async for sentence in divider.split_complete(response):
                        yield sentence
                    generation = "completed"
                finally:
                    if emitted:
                        await finish("".join(emitted), generation)
                return
            await finish(response, "completed")
            async for sentence in divider.split_complete(response):
                yield sentence

        @tts_filter(self._tts_preprocessor_config)
        @display_processor()
        async def render(sentence, actions):
            yield sentence, actions

        async def chat_with_decision_actions(input_data: BatchInput):
            # Per invocation: overlapping generators must not share decisions.
            decision_holder = {"value": DecisionResult()}
            emitted = []
            previous_decision = None
            async with aclosing(
                chat_with_safety(input_data, decision_holder, emitted)
            ) as stream:
                async for sentence in stream:
                    decision = decision_holder["value"]
                    first_sentence = previous_decision is not decision
                    previous_decision = decision
                    # Safety UI is independent of avatar/voice expression controls.
                    crisis_actions = {}
                    if first_sentence and decision.strategy.primary == "crisis_support":
                        crisis_actions = {
                            "strategy": decision.strategy.model_dump(),
                            "crisis_resources": crisis_resources_payload(),
                            "crisis_id": uuid4().hex,
                        }
                    if not self._expression_enabled:
                        actions = Actions(**crisis_actions)
                    else:
                        actions = Actions(
                            voice_style=decision.voice.style,
                            voice_speed=decision.voice.speed,
                            voice_energy=decision.voice.energy,
                            **crisis_actions,
                        )
                    # Read each sentence so a settings change applies to the next
                    # utterance, without mutating a shared engine or decision.
                    companion = companion_for(self)
                    preference = (
                        (companion.get("voice_preference", "current") or {})
                        if companion
                        else {}
                    )
                    if preference.get("mode") in {"preset", "custom"}:
                        actions.voice_id = preference.get("voice_id")
                    if preference.get("mode") == "custom":
                        actions.voice_instruction = preference.get("description")
                    if self._expression_enabled and first_sentence:
                        expression = self._live2d_model.emo_map.get(
                            decision.behavior.expression.lower(),
                            self._live2d_model.emo_map.get("neutral"),
                        )
                        if expression is not None:
                            actions.expressions = [expression]
                        actions.motion = decision.behavior.motion
                        actions.gaze = decision.behavior.gaze
                        actions.strategy = decision.strategy.model_dump()
                    async for output in render(sentence, actions):
                        emitted.append(output.display_text.text)
                        yield output

        return chat_with_decision_actions

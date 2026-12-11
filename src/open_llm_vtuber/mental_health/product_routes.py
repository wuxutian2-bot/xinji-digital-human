"""Product API for the active server-side local profile."""

from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from ..auth.routes import (
    UserStoreProvider,
    get_memory_mode,
    require_authenticated_user,
)
from ..chat_history_manager import delete_user_histories
from .companion_store import companion_for, utc_now
from .long_term import DIMENSIONS, SOURCES
from .schemas import DimensionName, UserStateReport
from .voice_preferences import VoicePreferences, VoicePreview, VoiceSelection


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Correction(StrictBody):
    emotion: dict[Literal["stress", "anxiety", "low_mood"], float] = Field(min_length=1)


class Feedback(StrictBody):
    value: Literal["helpful", "unhelpful", "unspecified"]


class ActionPlan(StrictBody):
    method: Literal["task_split", "breathing", "short_break", "other"]
    scene: Literal["speaking", "study", "relationships", "daily", "general"]
    dimension: DimensionName


class ActionStart(ActionPlan):
    score: int | None = Field(default=None, ge=0, le=10, strict=True)


class ActionReview(StrictBody):
    score: int = Field(ge=0, le=10, strict=True)


class ActionCreate(StrictBody):
    plan: ActionPlan | None = None
    text: str = Field(min_length=1, max_length=300)
    turn_id: str = Field(min_length=1, max_length=64)


class ActionUpdate(StrictBody):
    status: Literal["pending", "completed", "skipped"]
    feedback: Literal["helpful", "unhelpful", "unspecified"] = "unspecified"


class PersonalExperience(StrictBody):
    text: str = Field(min_length=1, max_length=300)
    scene: Literal["speaking", "study", "relationships", "daily", "general"]


class EpisodeCreate(StrictBody):
    scene: Literal["speaking", "study", "relationships", "daily", "general"] = "general"
    event_summary: str = Field(min_length=1, max_length=300)
    user_quote: str = Field(min_length=1, max_length=500)
    cognitive_pattern: str | None = Field(default=None, max_length=120)
    emotion_dimensions: list[DimensionName] = Field(default_factory=list)
    coping_method: str | None = Field(default=None, max_length=300)
    action_id: str | None = Field(default=None, max_length=64)
    before_record_id: str | None = Field(default=None, max_length=64)
    after_record_id: str | None = Field(default=None, max_length=64)


class EpisodeUpdate(StrictBody):
    scene: Literal["speaking", "study", "relationships", "daily", "general"] | None = None
    event_summary: str | None = Field(default=None, min_length=1, max_length=300)
    user_quote: str | None = Field(default=None, min_length=1, max_length=500)
    cognitive_pattern: str | None = Field(default=None, max_length=120)
    emotion_dimensions: list[DimensionName] | None = None
    coping_method: str | None = Field(default=None, max_length=300)


class Consent(StrictBody):
    accepted: bool
    retain_conversation: bool = False
    adult_confirmed: bool = False
    allow_cloud_processing: bool = False
    consent_version: str = Field("trial-v2", min_length=1, max_length=32)


class PairedReport(UserStateReport):
    paired_turn_id: str | None = Field(default=None, min_length=1, max_length=64)
    model_version: str | None = Field(default=None, min_length=1, max_length=64)


class ExperienceEvent(StrictBody):
    name: Literal[
        "visit",
        "task_complete",
        "task_failed",
        "return_visit",
        "interview_complete",
        "crisis_ack",
    ]
    duration_ms: float | None = Field(None, ge=0, le=86400000, allow_inf_nan=False)
    outcome: Literal["independent", "assisted", "abandoned"] | None = None


def weekly_review(trend):
    labels = {"stress": "压力", "anxiety": "焦虑感", "low_mood": "低落感"}
    if trend.get("method") == "kalman":
        lines = []
        for dim, metric in trend["fusion"]["dimensions"].items():
            line = f"{labels[dim]}本周有 {metric['observed_days']}/7 天直接记录"
            if metric["status"] == "usable":
                low, high = metric["interval80"]
                kind = "当日融合估计" if metric["age_days"] == 0 else "当日预测"
                line += f"，{kind} {metric['mean'] * 10:.1f}/10，80%模型区间 {low * 10:.1f}～{high * 10:.1f}"
                if metric["alert"]:
                    line += f"，自 {metric['alert_started_at']} 起持续高于个人基线"
            else:
                line += "，直接记录不足或已过期，暂不判断变化"
            lines.append(line + "。")
        return lines
    origins = {
        "system_estimate": "系统估计",
        "user_report": "你的自报",
        "user_correction": "你的纠正",
    }
    if trend.get("version") == "daily_v3":
        lines = []
        for source in SOURCES:
            for dim in DIMENSIONS:
                metric = trend["sources"][source]["dimensions"][dim]
                if not metric["observed_days"]:
                    continue
                line = f"{origins[source]}·{labels[dim]} 本周记录 {metric['observed_days']}/7 天"
                if (
                    metric["eligible_for_decision"]
                    and metric["weighted_mean"] is not None
                ):
                    line += f"，按日平滑值 {metric['weighted_mean'] * 10:.1f}/10"
                    if metric["interval80"] is not None:
                        low, high = metric["interval80"]
                        line += f"，80%重采样区间 {low * 10:.1f}～{high * 10:.1f}"
                else:
                    line += "，记录不足或已过期，暂不推断变化"
                if metric["alert"] == "rising":
                    line += f"，连续上升信号起点 {metric['alert_started_at']}"
                lines.append(line + "。")
        for dim, days in trend["source_disagreement"].items():
            if days:
                lines.append(
                    f"{labels[dim]}在 {len(days)} 天存在来源分歧，本维度历史判断优先参考自报。"
                )
        return lines or ["还没有足够记录，未填写的维度保持未知。"]
    lines = []
    for source in SOURCES:
        for dim in DIMENSIONS:
            m = trend["sources"][source]["dimensions"][dim]
            days = m["observed_days"]
            if not days:
                continue
            line = f"{origins[source]}·{labels[dim]}：本周有 {days}/7 天记录"
            if m["eligible_for_decision"] and m["mean"] is not None:
                line += f"，日均值的均值为 {m['mean'] * 10:.1f}/10"
            else:
                line += "，记录不足或已过期，暂不据此推断变化"
            if m["change"] is not None:
                line += f"，较前一周变化 {(m['change'] * 10 or 0):+.1f}"
            lines.append(line + "。")
    return lines or [
        "还没有足够的记录。可以从今天的一次自报开始，未填写的维度会保持未知。"
    ]


def init_product_routes(context, auth_service=None, voices=None, stores=None):
    voices = voices or VoicePreferences()
    stores = stores or UserStoreProvider(context)
    current_user: ContextVar = ContextVar("xinji_current_user", default=None)

    def no_cache(response: Response):
        response.headers["Cache-Control"] = "no-store"

    async def bind_user(request: Request):
        # Async on purpose: the ContextVar set here is copied into the worker
        # thread that runs the synchronous endpoint handlers.
        if get_memory_mode(context) == "multi_user":
            user = require_authenticated_user(request, auth_service)
            current_user.set(user)
            with stores.track_request(user.id):
                yield
        else:
            current_user.set(None)
            yield

    router = APIRouter(
        prefix="/api/companion",
        tags=["心迹"],
        dependencies=[Depends(no_cache), Depends(bind_user)],
    )

    def store():
        user = current_user.get()
        if user is not None:
            return stores.for_user(user.id)
        agent = getattr(context, "agent_engine", None)
        # Reuse agent.companion while its memory and user binding still match.
        result = companion_for(agent)
        if result is None:
            raise HTTPException(503, "我的心迹需要本机 SQLite 档案模式。")
        return result

    def item(kind, item_id):
        value = store().get(kind, item_id)
        if value is None:
            raise HTTPException(404, "当前档案中没有这条记录。")
        return value

    def writable_store():
        s = store()
        if (
            context.system_config.trial_mode
            and not s.effective_consent()["can_participate"]
        ):
            raise HTTPException(403, "请先阅读体验说明、确认已成年并选择是否参加。")
        return s

    @router.get("/profile")
    def profile(response: Response):
        response.headers["Cache-Control"] = "no-store"
        s = store()
        system = context.system_config
        user = current_user.get()
        consent_data = s.get("consent", "current")
        eff = s.effective_consent()
        try:
            agent_settings = context.character_config.agent_config.agent_settings
            cloud_fallback_available = (
                agent_settings.mental_health_agent.dialogue.fallback is not None
            )
        except AttributeError:
            cloud_fallback_available = False
        return {
            "label": user.display_name if user else system.trial_label,
            "trial_mode": system.trial_mode,
            "synthetic_demo": system.synthetic_demo,
            "consent": consent_data,
            "effective_consent": eff,
            "adult_confirmed": eff["adult_confirmed"],
            "can_participate": eff["can_participate"],
            "allow_cloud_processing": eff["allow_cloud_processing"],
            "cloud_fallback_available": cloud_fallback_available,
            "local_queue_supported": True,
            "multi_user": user is not None,
            **(
                {"user_id": user.id, "username": user.username} if user else {}
            ),
        }

    @router.put("/consent")
    def consent(body: Consent):
        s = store()
        can_participate = body.accepted and body.adult_confirmed
        body.retain_conversation = can_participate and body.retain_conversation
        body.allow_cloud_processing = can_participate and body.allow_cloud_processing
        result = s.put(
            "consent", "current", {**body.model_dump(), "timestamp": utc_now()}
        )
        s.event("consent_updated")
        return result

    @router.get("/voice")
    async def voice_status():
        return await voices.status(context, store())

    @router.post("/voice/preview")
    async def voice_preview(body: VoicePreview):
        s = writable_store()
        try:
            wav = await voices.preview(context, s, body.selection())
        except (httpx.HTTPError, OSError, ValueError):
            raise HTTPException(
                503, "声音试听暂时不可用，请稍后重试或使用默认声音。"
            ) from None
        return Response(
            wav, media_type="audio/wav", headers={"Cache-Control": "no-store"}
        )

    @router.put("/voice")
    async def voice_select(body: VoiceSelection):
        s = writable_store()
        try:
            return await voices.save(context, s, body)
        except (httpx.HTTPError, OSError, ValueError):
            raise HTTPException(
                503, "声音保存失败，请稍后重试或使用默认声音。"
            ) from None

    @router.delete("/profile")
    async def delete_profile():
        try:
            await voices.delete_profile(context, store())
        except (httpx.HTTPError, OSError, ValueError):
            raise HTTPException(
                503, "自定义音色尚未完整删除，请恢复声音服务后重试。"
            ) from None
        user = current_user.get()
        if user is not None:
            delete_user_histories(user.id)
        return {"ok": True}

    @router.get("/export")
    def export():
        data = store().export()
        data["synthetic_demo"] = context.system_config.synthetic_demo
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        return JSONResponse(
            data,
            headers={
                "Content-Disposition": f'attachment; filename="xinji-data-{stamp}.json"',
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @router.get("/states")
    def records(limit: int = Query(100, ge=1, le=1000)):
        return store().memory.list_records(limit=limit)

    @router.post("/states", status_code=201)
    async def self_report(body: UserStateReport):
        if body.timestamp > datetime.now(timezone.utc):
            raise HTTPException(422, "记录时间不能晚于现在。")
        s = writable_store()
        record_id = await s.memory.append("manual:self-report", body.to_state())
        s.event("self_report_created")
        return {"id": record_id}

    @router.post("/paired-reports", status_code=201)
    async def paired_report(body: PairedReport):
        """Capture blind self-report paired with pre-fusion system estimate snapshot."""
        if body.timestamp > datetime.now(timezone.utc):
            raise HTTPException(422, "记录时间不能晚于现在。")
        s = writable_store()
        turn = s.get("turn", body.paired_turn_id) if body.paired_turn_id else None
        if body.paired_turn_id and not turn:
            raise HTTPException(404, "未找到对应的系统估计轮次。")
        if turn is None:
            turns = s.turns(limit=1)
            turn = turns[0] if turns else None
        target_turn_id = turn.get("id") if turn else None
        if target_turn_id:
            existing_pairs = s.list("paired_report", limit=1000)
            if any(p.get("turn_id") == target_turn_id for p in existing_pairs):
                raise HTTPException(409, "该轮次已提交过盲评自报。")
        pre_fusion_system = None
        system_version = body.model_version
        system_timestamp = None
        if turn:
            est = turn.get("state_estimate") or {}
            pre_fusion_system = {
                dim: est.get("emotion", {}).get(dim)
                for dim in DIMENSIONS
                if dim in (est.get("observed_dimensions") or [])
            }
            system_version = system_version or est.get("estimator_source") or "unknown"
            system_timestamp = turn.get("timestamp")
        pairing_status = "paired" if pre_fusion_system else "missing_system_estimate"
        record_id = await s.memory.append("manual:paired-self-report", body.to_state())
        pair_payload = {
            "id": record_id,
            "turn_id": target_turn_id,
            "system_timestamp": system_timestamp,
            "self_report_timestamp": body.timestamp.isoformat(),
            "model_version": system_version or "unknown",
            "pre_fusion_system_scores": pre_fusion_system or {},
            "self_report_scores": {
                dim: val for dim, val in body.emotion.items() if val is not None
            },
            "blind_collected": True,
            "pairing_status": pairing_status,
        }
        s.put("paired_report", record_id, pair_payload)
        s.event("self_report_created")
        return {"id": record_id, "paired": pair_payload}

    @router.get("/paired-reports")
    def list_paired_reports(limit: int = Query(100, ge=1, le=1000)):
        return store().list("paired_report", limit=limit)

    @router.patch("/states/{record_id}")
    def correct(record_id: str, body: Correction):
        s = writable_store()
        try:
            found = s.memory.correct(record_id, body.model_dump())
        except ValueError:
            raise HTTPException(422, "分数必须在 0～1 之间。") from None
        if not found:
            raise HTTPException(404, "记录不存在。")
        s.invalidate_snapshots()
        s.event("state_corrected")
        return {"ok": True}

    @router.delete("/states/{record_id}")
    def delete(record_id: str):
        s = store()
        if not s.memory.delete(record_id=record_id):
            raise HTTPException(404, "记录不存在。")
        s.invalidate_snapshots(deleted_record_id=record_id)
        s.event("state_deleted")
        return {"ok": True}

    @router.get("/trend")
    async def trend():
        result = await store().memory.retrieve_trend()
        if result.version not in {"daily_v2", "daily_v3"}:
            raise HTTPException(409, "请为当前档案配置 daily_v2 或 daily_v3 趋势。")
        data = result.model_dump(mode="json")
        return {"trend": data, "review": weekly_review(data)}

    @router.get("/turns")
    def turns(limit: int = Query(100, ge=1, le=1000)):
        return store().turns(limit)

    @router.put("/turns/{turn_id}/feedback")
    def feedback(turn_id: str, body: Feedback):
        s = writable_store()
        result = s.update_turn(
            turn_id, feedback=body.value, feedback_updated_at=utc_now()
        )
        if result is None:
            raise HTTPException(404, "当前档案中没有这条记录。")
        s.event("response_feedback", outcome=body.value)
        return result

    @router.get("/actions")
    def actions():
        return store().action_history()

    @router.post("/actions", status_code=201)
    def create_action(body: ActionCreate):
        writable_store()
        turn = item("turn", body.turn_id)
        if turn.get("final_strategy") != "collaborative_problem_solving":
            raise HTTPException(409, "请先明确选择一起想办法，再保存你确认的小步骤。")
        try:
            return store().create_action(
                body.text,
                body.turn_id,
                plan=body.plan.model_dump() if body.plan else None,
                synthetic=turn.get("synthetic", context.system_config.synthetic_demo),
            )
        except ValueError as error:
            raise HTTPException(409, str(error)) from None

    def record_action(operation, action_id, *args):
        try:
            return operation(action_id, *args)
        except KeyError:
            raise HTTPException(404, "当前档案中没有这个小步骤。") from None
        except ValueError as error:
            raise HTTPException(409, str(error)) from None

    @router.put("/actions/{action_id}/start")
    def start_action(action_id: str, body: ActionStart):
        return record_action(
            writable_store().start_action,
            action_id,
            body.model_dump(exclude={"score"}),
            body.score,
        )

    @router.put("/actions/{action_id}/review")
    def review_action(action_id: str, body: ActionReview):
        return record_action(writable_store().review_action, action_id, body.score)

    @router.patch("/actions/{action_id}")
    def update_action(action_id: str, body: ActionUpdate):
        s = writable_store()
        if body.status != "completed" and body.feedback != "unspecified":
            raise HTTPException(422, "请完成小步骤后再评价帮助程度。")
        return record_action(s.update_action, action_id, body.status, body.feedback)

    @router.get("/experiences")
    def experiences():
        return store().list("experience", limit=-1)

    @router.put("/experiences/{action_id}")
    def save_experience(action_id: str, body: PersonalExperience):
        try:
            return writable_store().save_experience(action_id, body.text, body.scene)
        except KeyError:
            raise HTTPException(404, "当前档案中没有这个小步骤。") from None
        except ValueError as error:
            raise HTTPException(409, str(error)) from None

    @router.delete("/experiences/{action_id}")
    def delete_experience(action_id: str):
        store().delete_experience(action_id)
        return {"ok": True}

    @router.post("/experiences/{action_id}/reuse", status_code=201)
    def reuse_experience(action_id: str):
        try:
            return writable_store().create_action(
                experience_id=action_id, synthetic=context.system_config.synthetic_demo
            )
        except KeyError:
            raise HTTPException(404, "这条经验已不在当前档案中。") from None
        except ValueError as error:
            raise HTTPException(409, str(error)) from None

    @router.post("/events", status_code=201)
    def event(body: ExperienceEvent):
        return writable_store().event(**body.model_dump())

    @router.get("/episodes")
    def list_episodes(limit: int = Query(100, ge=1, le=1000)):
        return store().list_episodes(limit=limit)

    @router.post("/episodes", status_code=201)
    def create_episode(body: EpisodeCreate):
        s = writable_store()
        ep = s.create_episode(
            **body.model_dump(),
            synthetic=context.system_config.synthetic_demo,
        )
        s.event("episode_created")
        return ep

    @router.patch("/episodes/{episode_id}")
    def update_episode(episode_id: str, body: EpisodeUpdate):
        s = writable_store()
        changes = body.model_dump(exclude_unset=True)
        if not changes:
            raise HTTPException(422, "请至少提供一项要修改的情景记忆内容。")
        updated = s.update_episode(episode_id, changes)
        if updated is None:
            raise HTTPException(404, "当前档案中没有这条情景记忆。")
        s.invalidate_snapshots()
        s.event("episode_updated")
        return updated

    @router.delete("/episodes/{episode_id}")
    def delete_episode(episode_id: str):
        s = store()
        if not s.delete_episode(episode_id):
            raise HTTPException(404, "当前档案中没有这条情景记忆。")
        s.invalidate_snapshots()
        s.event("episode_deleted")
        return {"ok": True}

    return router

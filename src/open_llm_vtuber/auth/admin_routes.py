"""Administrator access to accounts, registration and aggregate service metrics."""

import asyncio
from collections.abc import Callable
import shutil
from time import monotonic
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
import httpx
from loguru import logger
from pydantic import BaseModel, ConfigDict, Field
from starlette.datastructures import MutableHeaders

from ..mental_health.dialogue_client import get_dialogue_route_metrics
from ..tts.breeze_tts import get_tts_route_metrics
from .routes import (
    UserStoreProvider,
    delete_account_data,
    extract_token_from_request,
    get_memory_mode,
)
from .service import AuthError, AuthService

Role = Literal["user", "admin"]
RegistrationMode = Literal["open", "invite_only", "closed"]
PROBE_TIMEOUT = 1.5


class AdminNoStoreMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] != "http" or not (
            path == "/api/admin" or path.startswith("/api/admin/")
        ):
            await self.app(scope, receive, send)
            return

        started = False

        async def no_store(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        try:
            await self.app(scope, receive, no_store)
        except Exception as error:
            if started:
                raise
            logger.error("Admin API failed: {}", type(error).__name__)
            response = JSONResponse(
                {"detail": "管理服务暂不可用，请稍后重试。"}, status_code=500
            )
            await response(scope, receive, no_store)


class AdminBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateUser(AdminBody):
    username: str = Field(max_length=128)
    password: str = Field(min_length=8, max_length=128)
    display_name: str | None = Field(None, max_length=32)
    role: Role = "user"


class UpdateUser(AdminBody):
    display_name: str | None = Field(None, max_length=32)
    role: Role | None = None
    disabled: bool | None = None


class ResetPassword(AdminBody):
    new_password: str = Field(min_length=8, max_length=128)


class RegistrationSettings(AdminBody):
    registration_mode: RegistrationMode


class CreateInvite(AdminBody):
    note: str = Field("", max_length=256)
    max_uses: int = Field(1, ge=1, le=2**63 - 1, strict=True)
    expires_days: int | None = Field(None, ge=1, strict=True)
    custom_code: str | None = Field(None, max_length=64)


async def _probe(client: httpx.AsyncClient, base_url, path, api_key=None):
    if not base_url:
        return {"online": False, "latency_ms": None}

    async def request():
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else None
        async with client.stream(
            "GET", f"{base_url.strip().rstrip('/')}{path}", headers=headers
        ) as response:
            return response.is_success

    started = monotonic()
    try:
        online = await asyncio.wait_for(request(), timeout=PROBE_TIMEOUT)
    except (httpx.HTTPError, httpx.InvalidURL, OSError, asyncio.TimeoutError):
        online = False
    return {"online": online, "latency_ms": round((monotonic() - started) * 1000)}


async def _probe_nodes(context):
    character = context.character_config
    mental_health = character.agent_config.agent_settings.mental_health_agent
    dialogue = getattr(mental_health, "dialogue", None)
    tts_config = getattr(character, "tts_config", None)
    breeze = getattr(tts_config, "breeze_tts", None)
    async with httpx.AsyncClient(timeout=PROBE_TIMEOUT, trust_env=False) as client:
        orpo_status, breeze_status = await asyncio.gather(
            _probe(
                client,
                getattr(dialogue, "base_url", None),
                "/models",
                getattr(dialogue, "llm_api_key", None),
            ),
            _probe(client, getattr(breeze, "base_url", None), "/health"),
        )
    return {"orpo": orpo_status, "breeze": breeze_status}


def init_admin_routes(
    context,
    auth_service: AuthService,
    *,
    voices=None,
    stores: UserStoreProvider | None = None,
    connection_count: Callable[[], int] = lambda: 0,
    disconnect_user=None,
) -> APIRouter:
    started = monotonic()
    stores = stores or UserStoreProvider(context)

    def require_admin(request: Request):
        if get_memory_mode(context) != "multi_user":
            raise HTTPException(404, "当前模式没有管理员后台。")
        user = auth_service.require_admin_session(extract_token_from_request(request))
        origin = request.headers.get("Origin")
        if origin and request.method not in {"GET", "HEAD"}:
            allowed = (
                getattr(getattr(context, "system_config", None), "allowed_origins", ())
                or ()
            )
            own_origin = f"{request.url.scheme}://{request.url.netloc}"
            if origin != own_origin and origin not in allowed:
                raise HTTPException(403, "请求来源不受信任。")
        return user

    class AdminRoute(APIRoute):
        def get_route_handler(self):
            handler = super().get_route_handler()

            async def handle(request: Request):
                try:
                    # Authorize before parsing input, even for an invalid request body.
                    request.state.admin_user = await run_in_threadpool(
                        require_admin, request
                    )
                    response = await handler(request)
                except RequestValidationError:
                    # FastAPI's default validation errors may echo passwords or codes.
                    response = JSONResponse(
                        {"detail": "输入无效，请检查填写的字段。"}, status_code=422
                    )
                except AuthError as error:
                    response = JSONResponse(
                        {"detail": error.message}, status_code=error.status
                    )
                except HTTPException as error:
                    response = JSONResponse(
                        {"detail": error.detail},
                        status_code=error.status_code,
                        headers=error.headers,
                    )
                response.headers["Cache-Control"] = "no-store"
                return response

            return handle

    router = APIRouter(prefix="/api/admin", tags=["管理员"], route_class=AdminRoute)

    @router.get("/overview")
    async def overview():
        stats, disk, nodes = await asyncio.gather(
            run_in_threadpool(auth_service.admin_overview),
            run_in_threadpool(shutil.disk_usage, "."),
            _probe_nodes(context),
        )
        return {
            **stats,
            "websocket_connections": connection_count(),
            "nodes": nodes,
            "routing": {
                "dialogue": get_dialogue_route_metrics(),
                "tts": get_tts_route_metrics(),
            },
            "uptime_seconds": int(monotonic() - started),
            "disk_free_bytes": disk.free,
        }

    @router.get("/users")
    def users():
        return {"users": auth_service.list_users()}

    @router.post("/users", status_code=201)
    def create_user(body: CreateUser):
        user = auth_service.admin_create_user(
            body.username, body.password, body.display_name, role=body.role
        )
        return {"user": user.to_public_dict()}

    @router.patch("/users/{user_id}")
    async def update_user(user_id: str, body: UpdateUser, request: Request):
        updated = await run_in_threadpool(
            auth_service.update_user,
            user_id,
            actor_id=request.state.admin_user.id,
            **body.model_dump(),
        )
        if body.disabled and disconnect_user is not None:
            await disconnect_user(user_id)
        return {"user": updated}

    @router.post("/users/{user_id}/reset-password")
    async def reset_password(user_id: str, body: ResetPassword):
        await run_in_threadpool(
            auth_service.admin_reset_password, user_id, body.new_password
        )
        if disconnect_user is not None:
            await disconnect_user(user_id)
        return {"ok": True}

    @router.post("/users/{user_id}/kick")
    async def kick_user(user_id: str):
        await run_in_threadpool(auth_service.kick_user, user_id)
        if disconnect_user is not None:
            await disconnect_user(user_id)
        return {"ok": True}

    @router.delete("/users/{user_id}")
    async def delete_user(user_id: str, request: Request):
        try:
            await delete_account_data(
                context,
                auth_service,
                stores,
                voices,
                user_id,
                actor_id=request.state.admin_user.id,
                disconnect_user=disconnect_user,
            )
        except (OSError, httpx.HTTPError):
            raise HTTPException(
                503, "账号已停用，个人数据清理未完成，请重试删除。"
            ) from None
        return {"ok": True}

    @router.get("/registration")
    def registration():
        return {"registration_mode": auth_service.get_registration_mode()}

    @router.put("/registration")
    def update_registration(body: RegistrationSettings):
        auth_service.set_registration_mode(body.registration_mode)
        return {"registration_mode": body.registration_mode}

    @router.get("/invites")
    def invites():
        return {"invites": auth_service.list_invite_codes()}

    @router.post("/invites", status_code=201)
    def create_invite(body: CreateInvite, request: Request):
        return {
            "invite": auth_service.create_invite_code(
                **body.model_dump(), created_by=request.state.admin_user.id
            )
        }

    @router.delete("/invites/{code}")
    def revoke_invite(code: str):
        auth_service.revoke_invite_code(code)
        return {"ok": True}

    return router

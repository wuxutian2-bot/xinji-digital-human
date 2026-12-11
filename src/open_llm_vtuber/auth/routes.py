"""HTTP routes and helpers for account login in multi_user mode."""

import asyncio
from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, Request, Response, WebSocket
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from ..chat_history_manager import delete_user_histories
from ..mental_health.companion_store import CompanionStore
from ..mental_health.sqlite_memory import SqlitePsychologicalMemoryService
from .service import AuthError, AuthService, UserRecord

SESSION_COOKIE_NAME = "xinji_session"


def memory_settings(context):
    """Return the mental-health memory settings or None when unavailable."""
    try:
        return context.character_config.agent_config.agent_settings.mental_health_agent.memory
    except AttributeError:
        return None


def get_memory_mode(context) -> str:
    """Safe lookup of the memory mode; tolerant of test doubles."""
    settings = memory_settings(context)
    mode = getattr(settings, "mode", None)
    return mode if isinstance(mode, str) else "local_user"


class UserStoreProvider:
    """Builds and caches one CompanionStore per authenticated user ID."""

    def __init__(self, context):
        self.context = context
        self._stores: dict[tuple[str, str], CompanionStore] = {}
        self._requests: dict[str, set[asyncio.Event]] = {}
        self.deletion_lock = asyncio.Lock()

    def for_user(self, user_id: str) -> CompanionStore:
        settings = memory_settings(self.context)
        if settings is None:
            raise HTTPException(503, "心迹需要启用结构化心理状态记忆。")
        path = settings.sqlite_path
        key = (path, user_id)
        store = self._stores.get(key)
        if store is None:
            memory = SqlitePsychologicalMemoryService(
                path,
                user_id,
                settings.recent_limit,
                trend_settings=settings.trend,
            )
            store = CompanionStore(memory)
            self._stores[key] = store
        return store

    def forget(self, user_id: str) -> None:
        for key in [k for k in self._stores if k[1] == user_id]:
            self._stores.pop(key, None)

    @contextmanager
    def track_request(self, user_id: str):
        requests = self._requests.setdefault(user_id, set())
        done = asyncio.Event()
        requests.add(done)
        try:
            yield
        finally:
            done.set()
            requests.remove(done)
            if not requests:
                del self._requests[user_id]

    async def wait_for_requests(self, user_id: str) -> None:
        await asyncio.gather(*(done.wait() for done in self._requests.get(user_id, ())))


def extract_token_from_request(request: Request) -> str | None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        return token
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip() or None
    return None


def extract_token_from_websocket(websocket: WebSocket) -> str | None:
    token = websocket.cookies.get(SESSION_COOKIE_NAME)
    if token:
        return token
    token = websocket.query_params.get("token")
    if token:
        return token
    header = websocket.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip() or None
    return None


def set_session_cookie(
    response: Response, request: Request, token: str, max_age: int
) -> None:
    secure = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )
    response.set_cookie(
        SESSION_COOKIE_NAME,
        token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")


def require_authenticated_user(
    request: Request, auth_service: AuthService | None
) -> UserRecord:
    user = (
        auth_service.get_user_by_token(extract_token_from_request(request))
        if auth_service
        else None
    )
    if user is None:
        raise HTTPException(401, "请先登录心迹账号。")
    return user


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(max_length=128)
    password: str = Field(max_length=256)
    display_name: str | None = Field(None, max_length=64)
    invite_code: str | None = Field(None, max_length=64)


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str = Field(max_length=64)


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


class AccountDelete(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(max_length=256)


async def delete_account_data(
    context,
    auth_service,
    stores,
    voices,
    user_id,
    *,
    actor_id,
    disconnect_user=None,
):
    """Revoke access before cleanup, and keep failed admin deletions retryable."""
    async with stores.deletion_lock:
        auth_service.begin_user_deletion(user_id, actor_id=actor_id)
        try:
            if disconnect_user is not None:
                await disconnect_user(user_id)
            await stores.wait_for_requests(user_id)
            store = stores.for_user(user_id)
            if voices is not None:
                await voices.delete_profile(context, store)
            else:
                with store.memory._connect() as db:
                    db.execute("PRAGMA secure_delete=ON")
                    db.execute("DELETE FROM states WHERE user_id=?", (user_id,))
                    db.execute(
                        "DELETE FROM companion_items WHERE user_id=?", (user_id,)
                    )
            delete_user_histories(user_id)
            stores.forget(user_id)
            auth_service.delete_user(user_id)
        except (Exception, asyncio.CancelledError):
            if actor_id == user_id:
                auth_service.cancel_self_deletion(user_id)
            raise


def init_auth_routes(
    context,
    auth_service: AuthService,
    voices=None,
    stores: UserStoreProvider | None = None,
    disconnect_user=None,
) -> APIRouter:
    stores = stores or UserStoreProvider(context)

    def no_cache(response: Response):
        response.headers["Cache-Control"] = "no-store"

    router = APIRouter(
        prefix="/api/auth", tags=["账号"], dependencies=[Depends(no_cache)]
    )

    def multi_user() -> bool:
        return get_memory_mode(context) == "multi_user"

    def fail(error: AuthError):
        raise HTTPException(error.status, error.message) from None

    def need_multi_user():
        if not multi_user():
            raise HTTPException(404, "当前为本机单人档案模式，不使用账号登录。")

    @router.get("/me")
    def me(request: Request):
        registration_mode = auth_service.get_registration_mode()
        if not multi_user():
            return {
                "mode": get_memory_mode(context),
                "registration_mode": registration_mode,
                "authenticated": True,
                "user": {
                    "id": "local",
                    "username": "local",
                    "display_name": "本机档案",
                    "created_at": None,
                },
            }
        user = auth_service.get_user_by_token(extract_token_from_request(request))
        return {
            "mode": "multi_user",
            "registration_mode": registration_mode,
            "authenticated": user is not None,
            "user": user.to_public_dict() if user else None,
        }

    def issue(
        request: Request, user: UserRecord, token: str, ttl: int, status_code: int
    ):
        response = JSONResponse(
            {"user": user.to_public_dict(), "token": token},
            status_code=status_code,
            headers={"Cache-Control": "no-store"},
        )
        set_session_cookie(response, request, token, ttl)
        return response

    @router.post("/register")
    def register(body: Credentials, request: Request):
        need_multi_user()
        try:
            auth_service.register(
                body.username,
                body.password,
                body.display_name,
                invite_code=body.invite_code,
            )
            user, token, ttl = auth_service.authenticate_with_session(
                body.username, body.password
            )
        except AuthError as error:
            fail(error)
        return issue(request, user, token, ttl, 201)

    @router.post("/login")
    def login(body: Credentials, request: Request):
        need_multi_user()
        try:
            user, token, ttl = auth_service.authenticate_with_session(
                body.username, body.password
            )
        except AuthError as error:
            fail(error)
        return issue(request, user, token, ttl, 200)

    @router.post("/logout")
    def logout(request: Request):
        auth_service.revoke_session(extract_token_from_request(request))
        response = JSONResponse({"ok": True})
        clear_session_cookie(response)
        return response

    @router.patch("/profile")
    def update_profile(body: ProfileUpdate, request: Request):
        need_multi_user()
        user = require_authenticated_user(request, auth_service)
        try:
            updated = auth_service.update_display_name(user.id, body.display_name)
        except AuthError as error:
            fail(error)
        return {"user": updated.to_public_dict()}

    @router.put("/password")
    def change_password(body: PasswordChange, request: Request):
        need_multi_user()
        user = require_authenticated_user(request, auth_service)
        try:
            auth_service.change_password(
                user.id, body.current_password, body.new_password
            )
            user, token, ttl = auth_service.authenticate_with_session(
                user.username, body.new_password
            )
        except AuthError as error:
            fail(error)
        return issue(request, user, token, ttl, 200)

    @router.delete("/account")
    async def delete_account(body: AccountDelete, request: Request):
        need_multi_user()
        user = require_authenticated_user(request, auth_service)
        if not auth_service.verify_user_password(user.id, body.password):
            raise HTTPException(401, "密码不正确，账号未注销。")
        try:
            await delete_account_data(
                context,
                auth_service,
                stores,
                voices,
                user.id,
                actor_id=user.id,
                disconnect_user=disconnect_user,
            )
        except AuthError as error:
            fail(error)
        response = JSONResponse({"ok": True})
        clear_session_cookie(response)
        return response

    return router

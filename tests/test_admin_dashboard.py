"""Regression tests for the administrator boundary and production data upgrade."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from time import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
import httpx
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from open_llm_vtuber import chat_history_manager as history
from open_llm_vtuber.auth import AuthError, AuthService
from open_llm_vtuber.auth.admin_routes import AdminNoStoreMiddleware, init_admin_routes
from open_llm_vtuber.auth.routes import UserStoreProvider, init_auth_routes
from open_llm_vtuber.auth.service import _hash_password, _token_hash
from open_llm_vtuber.mental_health.voice_preferences import VoicePreferences
from open_llm_vtuber.routes import ClientConnections, init_client_ws_route
from scripts import manage_admin
from tests.test_multi_user_auth import make_context

PASSWORD = "admin-tests-password"


class AdminServiceTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.db = self.root / "auth.sqlite3"

    def test_legacy_migration_preserves_account_hash_and_session(self):
        created_at = datetime.now(timezone.utc).isoformat()
        password_hash = _hash_password(PASSWORD)
        token = "legacy-session-token"
        with sqlite3.connect(self.db) as db:
            db.executescript("""
                CREATE TABLE users (
                    id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    display_name TEXT NOT NULL, password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    disabled INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE sessions (
                    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, created_at REAL NOT NULL,
                    expires_at REAL NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );
            """)
            db.execute(
                "INSERT INTO users VALUES ('legacy-id', 'legacy-user', '旧版昵称', ?, ?, ?, 0)",
                (password_hash, created_at, created_at),
            )
            db.execute(
                "INSERT INTO sessions VALUES (?, 'legacy-id', ?, ?)",
                (_token_hash(token), time(), time() + 60),
            )
        db.close()

        upgraded = AuthService(str(self.db))
        user = upgraded.authenticate("legacy-user", PASSWORD)
        self.assertEqual(
            (user.id, user.role, user.display_name), ("legacy-id", "user", "旧版昵称")
        )
        self.assertEqual(upgraded.get_user_by_token(token), user)
        self.assertEqual(upgraded.get_registration_mode(), "open")
        with AuthService(str(self.db))._connect() as db:
            self.assertEqual(
                tuple(
                    db.execute("SELECT password_hash, created_at FROM users").fetchone()
                ),
                (password_hash, created_at),
            )
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_last_admin_cannot_be_removed_by_concurrent_writers(self):
        auth = AuthService(str(self.db))
        admins = [
            auth.admin_create_user(name, PASSWORD, role="admin")
            for name in ("first@qq.com", "second@163.com")
        ]
        ready = Barrier(2)

        def demote(user_id):
            ready.wait(timeout=5)
            try:
                auth.set_user_role(user_id, "user")
            except AuthError as error:
                return error.status
            return 200

        with ThreadPoolExecutor(max_workers=2) as executor:
            self.assertEqual(
                sorted(executor.map(demote, (user.id for user in admins))), [200, 409]
            )
        remaining = next(user for user in auth.list_users() if user["role"] == "admin")
        for operation in (
            lambda: auth.set_user_disabled(remaining["id"], True),
            lambda: auth.delete_user(remaining["id"]),
        ):
            with self.assertRaises(AuthError) as rejected:
                operation()
            self.assertEqual(rejected.exception.status, 409)
        self.assertEqual(auth.count_active_admins(), 1)

    def test_cli_promotes_enables_lists_and_protects_last_admin(self):
        auth = AuthService(str(self.db))
        first = auth.register("first-admin@qq.com", PASSWORD)
        second = auth.register("second-admin@163.com", PASSWORD)
        auth.set_user_disabled(first.id, True)
        config = self.root / "config.yaml"
        config.write_text(
            "system_config:\n  auth_db_path: auth.sqlite3\n", encoding="utf-8"
        )
        script = Path(manage_admin.__file__).resolve()

        def cli(*args):
            return subprocess.run(
                [sys.executable, str(script), *args],
                cwd=self.root,
                capture_output=True,
                encoding="utf-8",
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                timeout=20,
            )

        first_promotion = cli(
            "--db", str(self.db), "promote", "--username", first.username.upper()
        )
        self.assertEqual(first_promotion.returncode, 0, first_promotion.stderr)
        self.assertEqual(auth.authenticate(first.username, PASSWORD).role, "admin")
        self.assertEqual(
            cli(
                "demote", "--db", str(self.db), "--username", first.username
            ).returncode,
            1,
        )
        self.assertEqual(
            cli(
                "promote", "--config", str(config), "--username", second.username
            ).returncode,
            0,
        )
        self.assertEqual(
            cli(
                "demote", "--db", str(self.db), "--username", first.username
            ).returncode,
            0,
        )
        result = cli("--config", str(config), "list")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            [
                {
                    "id": second.id,
                    "username": second.username,
                    "display_name": second.display_name,
                    "disabled": False,
                    "created_at": second.created_at,
                }
            ],
        )

    def test_cli_create_prompts_twice_without_accepting_password_arguments(self):
        auth = AuthService(str(self.db))
        auth.set_registration_mode("closed")
        command = [
            "--db",
            str(self.db),
            "create",
            "--username",
            "cli-admin@outlook.com",
            "--display-name",
            "管理员",
        ]
        with patch.object(
            manage_admin.getpass,
            "getpass",
            side_effect=[PASSWORD, "different-password"],
        ) as prompt:
            self.assertEqual(manage_admin.main(command), 1)
            self.assertEqual(prompt.call_count, 2)
        self.assertIsNone(auth.find_user("cli-admin@outlook.com"))
        with patch.object(
            manage_admin.getpass, "getpass", side_effect=[PASSWORD, PASSWORD]
        ):
            self.assertEqual(manage_admin.main(command), 0)
        self.assertEqual(auth.authenticate("cli-admin@outlook.com", PASSWORD).role, "admin")


class AdminHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        root = Path(temporary.name)
        os.chdir(root)
        self.context = make_context(str(root / "states.sqlite3"))
        self.auth = AuthService(str(root / "auth.sqlite3"))
        self.stores = UserStoreProvider(self.context)
        self.app = FastAPI()
        self.app.add_middleware(AdminNoStoreMiddleware)
        self.connections = ClientConnections()
        self.voices = VoicePreferences()
        self.app.include_router(
            init_client_ws_route(self.context, self.auth, self.connections)
        )
        shared = dict(
            voices=self.voices,
            stores=self.stores,
            disconnect_user=self.connections.disconnect_user,
        )
        self.app.include_router(init_auth_routes(self.context, self.auth, **shared))
        self.app.include_router(
            init_admin_routes(
                self.context,
                self.auth,
                connection_count=self.connections.count,
                **shared,
            )
        )
        self.admin = self.auth.admin_create_user("operator@gmail.com", PASSWORD, role="admin")
        self.admin_token, _ = self.auth.create_session(self.admin.id)

    def client(self, token=None):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(self.app),
            base_url="https://test",
            headers={"Authorization": f"Bearer {token}"} if token else {},
        )

    async def test_every_admin_endpoint_checks_mode_session_and_live_role(self):
        user = self.auth.register("ordinary@qq.com", PASSWORD)
        token, _ = self.auth.create_session(user.id)
        calls = [
            ("GET", "/overview", None),
            ("GET", "/users", None),
            ("POST", "/users", {"username": "new-account@163.com", "password": PASSWORD}),
            ("PATCH", f"/users/{user.id}", {"role": "admin"}),
            ("POST", f"/users/{user.id}/reset-password", {"new_password": PASSWORD}),
            ("POST", f"/users/{user.id}/kick", None),
            ("DELETE", f"/users/{user.id}", None),
            ("GET", "/registration", None),
            ("PUT", "/registration", {"registration_mode": "closed"}),
            ("GET", "/invites", None),
            ("POST", "/invites", {}),
            ("DELETE", "/invites/test", None),
        ]
        for mode, credential, expected in (
            ("multi_user", None, 401),
            ("multi_user", token, 403),
            ("local_user", self.admin_token, 404),
        ):
            self.context.character_config.agent_config.agent_settings.mental_health_agent.memory.mode = mode
            async with self.client(credential) as client:
                for method, path, body in calls:
                    with self.subTest(
                        method=method, path=path, mode=mode, expected=expected
                    ):
                        response = await client.request(
                            method, f"/api/admin{path}", json=body
                        )
                        self.assertEqual(response.status_code, expected, response.text)
                        self.assertEqual(
                            response.headers.get("Cache-Control"), "no-store"
                        )
                self.assertEqual(
                    (await client.post("/api/admin/users", content=b"{")).status_code,
                    expected,
                )

        self.context.character_config.agent_config.agent_settings.mental_health_agent.memory.mode = "multi_user"
        self.auth.set_user_role(user.id, "admin")
        async with self.client(token) as client:
            self.assertEqual((await client.get("/api/admin/users")).status_code, 200)
            self.auth.set_user_role(user.id, "user")
            self.assertEqual((await client.get("/api/admin/users")).status_code, 403)
            # An older disabled account could still have an unexpired session row.
            with self.auth._connect() as db:
                db.execute(
                    "UPDATE users SET role='admin', disabled=1 WHERE id=?", (user.id,)
                )
            self.assertEqual((await client.get("/api/admin/users")).status_code, 403)
            self.auth.set_user_disabled(user.id, True)
            self.assertEqual((await client.get("/api/admin/users")).status_code, 401)

    async def test_closed_and_invite_only_registration_are_atomic(self):
        async with self.client(self.admin_token) as admin, self.client() as public:
            self.assertEqual(
                (await public.get("/api/auth/me")).json()["registration_mode"], "open"
            )
            self.assertEqual(
                (
                    await admin.put(
                        "/api/admin/registration", json={"registration_mode": "closed"}
                    )
                ).status_code,
                200,
            )
            self.assertEqual(
                (await public.get("/api/auth/me")).json()["registration_mode"], "closed"
            )
            rejected = await public.post(
                "/api/auth/register",
                json={"username": "blocked@qq.com", "password": PASSWORD},
            )
            self.assertEqual(rejected.status_code, 403)
            self.assertEqual(
                rejected.json()["detail"], "当前暂停公开注册，请联系管理员开户。"
            )
            mode = await admin.put(
                "/api/admin/registration", json={"registration_mode": "invite_only"}
            )
            self.assertEqual(mode.status_code, 200)
            self.assertEqual(
                (await admin.get("/api/admin/registration")).json(), mode.json()
            )
            for code in ("limited", "expired", "revoked", "rollback"):
                result = await admin.post(
                    "/api/admin/invites", json={"custom_code": code, "expires_days": 1}
                )
                self.assertEqual(result.status_code, 201, result.text)
                self.assertEqual(result.json()["invite"]["created_by"], self.admin.id)
            self.assertEqual(
                (await admin.delete("/api/admin/invites/revoked")).status_code, 200
            )
            with self.auth._connect() as db:
                expired = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
                db.execute(
                    "UPDATE invite_codes SET expires_at=? WHERE code='expired'",
                    (expired,),
                )

            async def register(username, invite_code=None):
                return await public.post(
                    "/api/auth/register",
                    json={
                        "username": username,
                        "password": PASSWORD,
                        "invite_code": invite_code,
                    },
                )

            for code in (None, "missing", "expired", "revoked"):
                self.assertEqual((await register("denied@qq.com", code)).status_code, 403)
            attempts = await asyncio.gather(
                *(register(f"entrant-{i}@qq.com", "limited") for i in range(6))
            )
            self.assertEqual(
                sorted(response.status_code for response in attempts), [201] + [403] * 5
            )
            self.assertEqual(
                (await register(self.admin.username, "rollback")).status_code, 409
            )
            self.assertEqual(
                (await register("rollback-entrant@163.com", "rollback")).status_code, 201
            )
            codes = {
                item["code"]: item
                for item in (await admin.get("/api/admin/invites")).json()["invites"]
            }
            self.assertEqual(codes["limited"]["used_count"], 1)
            self.assertEqual(codes["rollback"]["used_count"], 1)
            self.assertFalse(any(item["active"] for item in codes.values()))

    async def test_account_creation_disable_kick_and_reset_revoke_every_token(self):
        self.auth.set_registration_mode("closed")
        async with self.client(self.admin_token) as admin, self.client() as public:
            response = await admin.post(
                "/api/admin/users",
                json={"username": "managed@outlook.com", "password": PASSWORD, "role": "user"},
            )
            self.assertEqual(response.status_code, 201, response.text)
            account = response.json()["user"]
            target = f"/api/admin/users/{account['id']}"
            for method, suffix, body in (
                ("PATCH", "", {"disabled": True}),
                ("POST", "/kick", None),
                (
                    "POST",
                    "/reset-password",
                    {"new_password": "new-admin-test-password"},
                ),
            ):
                tokens = [self.auth.create_session(account["id"])[0] for _ in range(3)]
                response = await admin.request(method, target + suffix, json=body)
                self.assertEqual(response.status_code, 200, response.text)
                for token in tokens:
                    async with self.client(token) as revoked:
                        self.assertFalse(
                            (await revoked.get("/api/auth/me")).json()["authenticated"]
                        )
                if method == "PATCH":
                    login = await public.post(
                        "/api/auth/login",
                        json={"username": "managed@outlook.com", "password": PASSWORD},
                    )
                    self.assertEqual(login.status_code, 401)
                    patch_response = await admin.patch(
                        target, json={"disabled": False, "display_name": "新昵称"}
                    )
                    self.assertEqual(
                        patch_response.json()["user"]["display_name"], "新昵称"
                    )
            self.assertEqual(
                (
                    await public.post(
                        "/api/auth/login",
                        json={"username": "managed@outlook.com", "password": PASSWORD},
                    )
                ).status_code,
                401,
            )
            self.assertEqual(
                (
                    await public.post(
                        "/api/auth/login",
                        json={
                            "username": "managed@outlook.com",
                            "password": "new-admin-test-password",
                        },
                    )
                ).status_code,
                200,
            )

    async def test_admin_self_protection_and_secret_validation_errors(self):
        target = f"/api/admin/users/{self.admin.id}"
        async with self.client(self.admin_token) as client:
            for body in (
                {"disabled": True},
                {"role": "user"},
                {"role": "user", "display_name": "attempted"},
            ):
                self.assertEqual(
                    (await client.patch(target, json=body)).status_code, 403
                )
            self.assertEqual((await client.delete(target)).status_code, 403)
            self.assertEqual(
                (
                    await client.request(
                        "DELETE", "/api/auth/account", json={"password": PASSWORD}
                    )
                ).status_code,
                403,
            )
            self.assertEqual(self.auth.count_active_admins(), 1)
            sensitive = "X" * 129
            reset = await client.post(
                target + "/reset-password", json={"new_password": sensitive}
            )
            self.assertEqual(reset.status_code, 422)
            self.assertNotIn(sensitive, reset.text)
            bad_origin = await client.post(
                target + "/kick", headers={"Origin": "https://untrusted.invalid"}
            )
            self.assertEqual(bad_origin.status_code, 403)
            self.assertIsNotNone(self.auth.get_user_by_token(self.admin_token))

    def private_records(self, user_id):
        store = self.stores.for_user(user_id)
        with store.memory._connect() as db:
            db.execute(
                "INSERT INTO states VALUES (?, ?, 'test', 0, ?, NULL)",
                (user_id, user_id, '"PRIVATE_MOOD"'),
            )
        store.put("turn", "private-turn", {"text": "PRIVATE_CRISIS"})
        scope = history.create_new_history("test", user_id=user_id)
        history.store_message(
            "test", scope, "human", "PRIVATE_MESSAGE", user_id=user_id
        )
        return store

    async def test_admin_delete_removes_only_target_and_cleans_owned_voice(self):
        target = self.auth.register("to-delete@qq.com", PASSWORD)
        target_token, _ = self.auth.create_session(target.id)
        other = self.auth.register("keep-user@163.com", PASSWORD)
        target_store = self.private_records(target.id)
        self.private_records(other.id)
        voice_name = f"user_{target.id}"
        engine = SimpleNamespace(
            base_url="http://breeze",
            voices_dir=self.auth.db_path.parent,
            delete_voice=AsyncMock(),
        )
        target_store.put("voice_owned", voice_name, {"base_url": engine.base_url})
        async with (
            self.client(self.admin_token) as admin,
            self.client(target_token) as revoked,
        ):
            path = f"/api/admin/users/{target.id}"
            blocked = await admin.delete(path)
            self.assertEqual(blocked.status_code, 503)
            self.assertFalse(
                (await revoked.get("/api/auth/me")).json()["authenticated"]
            )
            self.assertEqual(
                (await admin.patch(path, json={"disabled": False})).status_code, 409
            )
            with patch.object(self.voices, "engine", return_value=engine):
                removed = await admin.delete(path)
            self.assertEqual(removed.status_code, 200, removed.text)
        engine.delete_voice.assert_awaited_once_with(voice_name)
        self.assertIsNone(self.auth.find_user(target.username))
        with target_store.memory._connect() as db:
            for table in ("states", "companion_items"):
                self.assertEqual(
                    [row[0] for row in db.execute(f"SELECT user_id FROM {table}")],
                    [other.id],
                )
        self.assertEqual(history.get_history_list("test", user_id=target.id), [])
        self.assertEqual(len(history.get_history_list("test", user_id=other.id)), 1)

    async def test_deletion_waits_for_a_previously_authenticated_profile_request(self):
        target = self.auth.register("pending-write@gmail.com", PASSWORD)
        token, _ = self.auth.create_session(target.id)
        store = self.stores.for_user(target.id)
        drain_started = asyncio.Event()
        wait_for_requests = self.stores.wait_for_requests

        async def wait_and_report(user_id):
            drain_started.set()
            await wait_for_requests(user_id)

        async with self.client(self.admin_token) as admin:
            with patch.object(
                self.stores, "wait_for_requests", side_effect=wait_and_report
            ):
                with self.stores.track_request(target.id):
                    deletion = asyncio.create_task(
                        admin.delete(f"/api/admin/users/{target.id}")
                    )
                    await asyncio.wait_for(drain_started.wait(), timeout=5)
                    self.assertIsNone(self.auth.get_user_by_token(token))
                    self.assertFalse(deletion.done())
                    store.put(
                        "turn", "pending-turn", {"text": "synthetic pending write"}
                    )
                self.assertEqual((await deletion).status_code, 200)
        self.assertIsNone(store.get("turn", "pending-turn"))

    async def test_overview_and_user_list_are_metadata_only_with_parallel_probes(self):
        self.private_records(self.admin.id)
        character = self.context.character_config
        mental_health = character.agent_config.agent_settings.mental_health_agent
        mental_health.dialogue = SimpleNamespace(
            base_url="http://orpo/v1", llm_api_key="probe-key"
        )
        character.tts_config = SimpleNamespace(
            breeze_tts=SimpleNamespace(base_url="http://breeze")
        )
        requests = []
        ready = asyncio.Event()

        async def probe(request):
            requests.append((request.url.path, request.headers.get("authorization")))
            if len(requests) == 2:
                ready.set()
            await ready.wait()
            return httpx.Response(
                200 if request.url.host == "orpo" else 503,
                text="PRIVATE_PROBE_RESPONSE",
            )

        nodes_client = httpx.AsyncClient(transport=httpx.MockTransport(probe))
        async with self.client(self.admin_token) as admin:
            with patch(
                "open_llm_vtuber.auth.admin_routes.httpx.AsyncClient",
                return_value=nodes_client,
            ):
                overview = await admin.get("/api/admin/overview")
            accounts = await admin.get("/api/admin/users")
        for response in (overview, accounts):
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            for prohibited in (
                "PRIVATE_",
                "password_hash",
                "chat_history",
                "probe-key",
                "token_hash",
                PASSWORD,
            ):
                self.assertNotIn(prohibited, response.text)
        data = overview.json()
        self.assertCountEqual(
            requests, [("/v1/models", "Bearer probe-key"), ("/health", None)]
        )
        self.assertTrue(data["nodes"]["orpo"]["online"])
        self.assertFalse(data["nodes"]["breeze"]["online"])
        self.assertEqual(data["active_sessions"], 1)
        self.assertEqual(data["total_users"], 1)
        self.assertEqual(
            set(data["routing"]["dialogue"]),
            {
                "local_orpo",
                "fallback_deepseek",
                "local_busy_declined_cloud",
                "last_switch_at",
            },
        )
        self.assertEqual(
            set(data["routing"]["tts"]),
            {"breeze", "fallback_edge", "silent", "last_switch_at"},
        )
        self.assertEqual(
            set(accounts.json()["users"][0]),
            {
                "id",
                "username",
                "display_name",
                "created_at",
                "role",
                "disabled",
                "active_sessions",
                "deletion_pending",
            },
        )

    async def test_revoked_client_websocket_is_closed_and_connection_count_updates(
        self,
    ):
        user = self.auth.register("socket-user@qq.com", PASSWORD)
        token, _ = self.auth.create_session(user.id)

        with patch(
            "open_llm_vtuber.websocket_handler.WebSocketHandler.handle_new_connection",
            new=AsyncMock(),
        ):
            with TestClient(self.app, base_url="https://test") as client:
                headers = {"Authorization": f"Bearer {self.admin_token}"}
                with client.websocket_connect(f"/client-ws?token={token}") as socket:
                    self.assertEqual(
                        client.get("/api/admin/overview", headers=headers).json()[
                            "websocket_connections"
                        ],
                        1,
                    )
                    response = client.post(
                        f"/api/admin/users/{user.id}/kick", headers=headers
                    )
                    self.assertEqual(response.status_code, 200)
                    with self.assertRaises(WebSocketDisconnect) as disconnected:
                        socket.receive_text()
                    self.assertEqual(disconnected.exception.code, 4401)
                self.assertEqual(
                    client.get("/api/admin/overview", headers=headers).json()[
                        "websocket_connections"
                    ],
                    0,
                )


if __name__ == "__main__":
    unittest.main()

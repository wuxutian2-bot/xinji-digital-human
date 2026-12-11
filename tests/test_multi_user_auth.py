"""Multi-user accounts: registration, sessions and strict per-user isolation."""

from datetime import datetime, timezone
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import httpx
from fastapi import FastAPI
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from open_llm_vtuber import chat_history_manager as history
from open_llm_vtuber.auth import AuthService
from open_llm_vtuber.auth.routes import UserStoreProvider, init_auth_routes
from open_llm_vtuber.mental_health.long_term import TrendSettings
from open_llm_vtuber.mental_health.product_routes import init_product_routes
from open_llm_vtuber.mental_health.voice_preferences import VoicePreferences
from open_llm_vtuber.routes import init_client_ws_route
from open_llm_vtuber.server import SPAStaticFiles


def make_context(db_path: str, mode: str = "multi_user"):
    memory = SimpleNamespace(
        mode=mode,
        sqlite_path=db_path,
        recent_limit=5,
        trend=TrendSettings(version="daily_v2"),
    )
    agent_settings = SimpleNamespace(
        mental_health_agent=SimpleNamespace(memory=memory)
    )
    return SimpleNamespace(
        character_config=SimpleNamespace(
            agent_config=SimpleNamespace(agent_settings=agent_settings)
        ),
        system_config=SimpleNamespace(
            trial_label="本机档案", trial_mode=False, synthetic_demo=False
        ),
        agent_engine=None,
        tts_engine=None,
    )


def report(stress=0.4):
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "emotion": {"stress": stress},
    }


class MultiUserAuthTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = TemporaryDirectory()
        self.cwd = os.getcwd()
        os.chdir(self.temp.name)
        root = Path(self.temp.name)
        self.context = make_context(str(root / "states.sqlite3"))
        self.auth = AuthService(str(root / "auth.sqlite3"))
        voices = VoicePreferences()
        stores = UserStoreProvider(self.context)
        self.app = FastAPI()
        self.app.include_router(
            init_auth_routes(self.context, self.auth, voices=voices, stores=stores)
        )
        self.app.include_router(
            init_product_routes(
                self.context, auth_service=self.auth, voices=voices, stores=stores
            )
        )
        self.app.include_router(
            init_client_ws_route(self.context_for_ws(), auth_service=self.auth)
        )

    def context_for_ws(self):
        # The WebSocket route only needs the mode before any user connects.
        return self.context

    async def asyncTearDown(self):
        os.chdir(self.cwd)
        self.temp.cleanup()

    def client(self):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(self.app), base_url="http://test"
        )

    async def register(self, client, name, password="correct-horse-1", display_name=None):
        payload = {"username": name, "password": password}
        if display_name is not None:
            payload["display_name"] = display_name
        response = await client.post("/api/auth/register", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["user"]

    async def test_register_login_logout_and_password_rules(self):
        async with self.client() as c:
            self.assertFalse((await c.get("/api/auth/me")).json()["authenticated"])
            user = await self.register(c, "xiaoming@qq.com", display_name="小明")
            self.assertEqual(user["display_name"], "小明")
            me = (await c.get("/api/auth/me")).json()
            self.assertTrue(me["authenticated"])
            self.assertEqual(me["user"]["id"], user["id"])
            self.assertNotIn("password", str(me).lower())

            dup = await c.post(
                "/api/auth/register",
                json={"username": "xiaoming@qq.com", "password": "another-pass-1"},
            )
            self.assertEqual(dup.status_code, 409)
            short = await c.post(
                "/api/auth/register",
                json={"username": "abc@163.com", "password": "short"},
            )
            self.assertEqual(short.status_code, 400)

            await c.post("/api/auth/logout")
            self.assertFalse((await c.get("/api/auth/me")).json()["authenticated"])
            bad = await c.post(
                "/api/auth/login",
                json={"username": "xiaoming@qq.com", "password": "wrong-pass-1"},
            )
            self.assertEqual(bad.status_code, 401)
            ok = await c.post(
                "/api/auth/login",
                json={"username": "xiaoming@qq.com", "password": "correct-horse-1"},
            )
            self.assertEqual(ok.status_code, 200)
            self.assertTrue((await c.get("/api/auth/me")).json()["authenticated"])

    async def test_email_registration_and_case_insensitive_login(self):
        async with self.client() as c:
            res = await c.post(
                "/api/auth/register",
                json={
                    "username": "wuxutian2@gmail.com",
                    "password": "correct-horse-1",
                },
            )
            self.assertEqual(res.status_code, 201, res.text)
            user = res.json()["user"]
            self.assertEqual(user["username"], "wuxutian2@gmail.com")
            self.assertEqual(user["display_name"], "wuxutian2")

            await c.post("/api/auth/logout")
            login = await c.post(
                "/api/auth/login",
                json={"username": "Wuxutian2@Gmail.com", "password": "correct-horse-1"},
            )
            self.assertEqual(login.status_code, 200, login.text)

            for supported in (
                "demo@163.com",
                "demo@outlook.com",
                "demo@hotmail.com",
                "demo@icloud.com",
                "student@tsinghua.edu.cn",
            ):
                ok = await c.post(
                    "/api/auth/register",
                    json={
                        "username": supported,
                        "password": "correct-horse-1",
                        "display_name": "中文昵称",
                    },
                )
                self.assertEqual(ok.status_code, 201, f"{supported}: {ok.text}")
                self.assertEqual(ok.json()["user"]["display_name"], "中文昵称")

            for rejected in (
                "asdg",
                "zjl",
                "小明",
                "bad@email",
                "user@unknown-domain.xyz",
                "a..b@qq.com",
                "a@edu.cn",
            ):
                bad = await c.post(
                    "/api/auth/register",
                    json={"username": rejected, "password": "correct-horse-1"},
                )
                self.assertEqual(bad.status_code, 400, f"should reject {rejected}")

    async def test_password_is_hashed_and_token_not_stored_raw(self):
        async with self.client() as c:
            body = await c.post(
                "/api/auth/register",
                json={"username": "hash-user@gmail.com", "password": "correct-horse-1"},
            )
            token = body.json()["token"]
        with self.auth._connect() as db:
            stored = db.execute("SELECT password_hash FROM users").fetchone()[0]
            hashes = [r[0] for r in db.execute("SELECT token_hash FROM sessions")]
        self.assertTrue(stored.startswith("scrypt$"))
        self.assertNotIn("correct-horse-1", stored)
        self.assertNotIn(token, hashes)

    async def test_profile_and_password_change(self):
        async with self.client() as c:
            await self.register(c, "alice@163.com")
            renamed = await c.patch("/api/auth/profile", json={"display_name": "爱丽丝"})
            self.assertEqual(renamed.json()["user"]["display_name"], "爱丽丝")
            wrong = await c.put(
                "/api/auth/password",
                json={"current_password": "nope-nope-1", "new_password": "brand-new-pass-1"},
            )
            self.assertEqual(wrong.status_code, 401)
            changed = await c.put(
                "/api/auth/password",
                json={
                    "current_password": "correct-horse-1",
                    "new_password": "brand-new-pass-1",
                },
            )
            self.assertEqual(changed.status_code, 200)
            await c.post("/api/auth/logout")
            relog = await c.post(
                "/api/auth/login",
                json={"username": "alice@163.com", "password": "brand-new-pass-1"},
            )
            self.assertEqual(relog.status_code, 200)

    async def test_companion_requires_login_and_websocket_is_rejected(self):
        async with self.client() as c:
            for path in ("/api/companion/profile", "/api/companion/states"):
                self.assertEqual((await c.get(path)).status_code, 401)
        with TestClient(self.app) as sync_client:
            with self.assertRaises(WebSocketDisconnect) as raised:
                with sync_client.websocket_connect("/client-ws"):
                    self.fail("Unauthenticated WebSocket was accepted")
            self.assertEqual(raised.exception.code, 4401)

    async def test_users_cannot_see_or_change_each_others_data(self):
        async with self.client() as a, self.client() as b:
            await self.register(a, "user-a@qq.com")
            await self.register(b, "user-b@163.com")
            created = await a.post("/api/companion/states", json=report(0.9))
            self.assertEqual(created.status_code, 201, created.text)
            record_id = created.json()["id"]
            self.assertEqual(len((await a.get("/api/companion/states")).json()), 1)

            for path in ("states", "turns", "actions", "experiences"):
                self.assertEqual(
                    (await b.get(f"/api/companion/{path}")).json(), [], path
                )
            self.assertEqual(
                (
                    await b.patch(
                        f"/api/companion/states/{record_id}",
                        json={"emotion": {"stress": 0.1}},
                    )
                ).status_code,
                404,
            )
            self.assertEqual(
                (await b.delete(f"/api/companion/states/{record_id}")).status_code, 404
            )
            export_b = (await b.get("/api/companion/export")).json()
            self.assertEqual(export_b["states"], [])
            profile_a = (await a.get("/api/companion/profile")).json()
            profile_b = (await b.get("/api/companion/profile")).json()
            self.assertNotEqual(profile_a["user_id"], profile_b["user_id"])
            self.assertTrue(profile_a["multi_user"])

    async def test_chat_history_is_scoped_per_user(self):
        a = history.create_new_history("conf", user_id="user-a")
        history.store_message("conf", a, "human", "只有 A 能看到", user_id="user-a")
        self.assertEqual(len(history.get_history_list("conf", user_id="user-a")), 1)
        self.assertEqual(history.get_history_list("conf", user_id="user-b"), [])
        self.assertEqual(history.get_history("conf", a, user_id="user-b"), [])
        self.assertFalse(history.delete_history("conf", a, user_id="user-b"))
        self.assertEqual(history.get_history_list("conf"), [])
        # Traversal attempts collapse to a basename inside the user's own folder.
        self.assertEqual(history.get_history("conf", "../x", user_id="user-a"), [])
        self.assertEqual(history.get_history("conf", "../../user-a/conf/" + a, user_id="user-b"), [])
        with self.assertRaises(ValueError):
            history.get_history("conf", a, user_id="..")

    async def test_delete_account_only_removes_that_users_data(self):
        async with self.client() as a, self.client() as b:
            user_a = await self.register(a, "user-a@qq.com")
            user_b = await self.register(b, "user-b@163.com")
            await a.post("/api/companion/states", json=report(0.8))
            await b.post("/api/companion/states", json=report(0.2))
            hist_a = history.create_new_history("conf", user_id=user_a["id"])
            history.store_message("conf", hist_a, "human", "a", user_id=user_a["id"])
            hist_b = history.create_new_history("conf", user_id=user_b["id"])
            history.store_message("conf", hist_b, "human", "b", user_id=user_b["id"])

            wrong = await a.request(
                "DELETE", "/api/auth/account", json={"password": "bad-password-1"}
            )
            self.assertEqual(wrong.status_code, 401)
            gone = await a.request(
                "DELETE", "/api/auth/account", json={"password": "correct-horse-1"}
            )
            self.assertEqual(gone.status_code, 200)
            self.assertFalse((await a.get("/api/auth/me")).json()["authenticated"])
            self.assertEqual(
                (
                    await a.post(
                        "/api/auth/login",
                        json={"username": "user-a@qq.com", "password": "correct-horse-1"},
                    )
                ).status_code,
                401,
            )
            self.assertEqual(history.get_history_list("conf", user_id=user_a["id"]), [])
            self.assertEqual(len((await b.get("/api/companion/states")).json()), 1)
            self.assertEqual(len(history.get_history_list("conf", user_id=user_b["id"])), 1)

    async def test_clearing_profile_removes_server_side_history(self):
        async with self.client() as c:
            user = await self.register(c, "solo-user@outlook.com")
            await c.post("/api/companion/states", json=report())
            hist = history.create_new_history("conf", user_id=user["id"])
            history.store_message("conf", hist, "human", "hi", user_id=user["id"])
            self.assertEqual((await c.delete("/api/companion/profile")).status_code, 200)
            self.assertEqual((await c.get("/api/companion/states")).json(), [])
            self.assertEqual(history.get_history_list("conf", user_id=user["id"]), [])

    async def test_local_mode_keeps_single_profile_without_accounts(self):
        local_context = make_context(str(Path(self.temp.name) / "local.sqlite3"), "local_user")
        app = FastAPI()
        app.include_router(init_auth_routes(local_context, self.auth))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as c:
            me = (await c.get("/api/auth/me")).json()
            self.assertTrue(me["authenticated"])
            self.assertEqual(me["mode"], "local_user")
            self.assertEqual(
                (
                    await c.post(
                        "/api/auth/register",
                        json={"username": "nobody", "password": "correct-horse-1"},
                    )
                ).status_code,
                404,
            )


class SPAStaticFilesTests(unittest.TestCase):
    def test_client_routes_fall_back_to_index_but_missing_assets_do_not(self):
        with TemporaryDirectory() as directory:
            Path(directory, "index.html").write_text("<html>spa</html>", encoding="utf-8")
            Path(directory, "app.js").write_text("1", encoding="utf-8")
            app = FastAPI()
            app.mount("/", SPAStaticFiles(directory=directory, html=True))
            client = TestClient(app)
            for route in ("/", "/login", "/insights", "/journey"):
                response = client.get(route)
                self.assertEqual(response.status_code, 200, route)
                self.assertIn("spa", response.text)
            self.assertEqual(client.get("/missing.js").status_code, 404)
            self.assertEqual(client.get("/app.js").status_code, 200)


if __name__ == "__main__":
    unittest.main()

"""End-to-end Playwright + API verification for blind paired self-reports (Task 03)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def run_server(db_path_str: str, port: int) -> None:
    sys.path.insert(0, str(ROOT / "src"))
    import uvicorn
    from fastapi import FastAPI
    from fastapi.staticfiles import StaticFiles

    from open_llm_vtuber.mental_health.companion_store import CompanionStore
    from open_llm_vtuber.mental_health.product_routes import init_product_routes
    from open_llm_vtuber.mental_health.sqlite_memory import SqlitePsychologicalMemoryService

    mem = SqlitePsychologicalMemoryService(Path(db_path_str), user_id="blind_user")
    store = CompanionStore(mem)
    store.put(
        "consent",
        "current",
        {
            "accepted": True,
            "adult_confirmed": True,
            "retain_conversation": True,
            "allow_cloud_processing": False,
        },
    )
    store.put(
        "turn",
        "turn-with-est",
        {
            "id": "turn-with-est",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "state_estimate": {
                "estimator_source": "mental-health-orpo",
                "observed_dimensions": ["stress", "anxiety"],
                "emotion": {"stress": 0.62, "anxiety": 0.45},
            },
            "final_strategy": "empathize",
            "sent_segments": [],
        },
    )

    ctx = SimpleNamespace(
        system_config=SimpleNamespace(
            trial_mode=True,
            trial_label="盲评验证",
            synthetic_demo=False,
        ),
        agent_engine=SimpleNamespace(
            memory=mem,
            _psychological_memory=mem,
            _psychological_memory_scope="user_scoped",
            support_mode="companion",
            companion=store,
        ),
        history_uid="hist-blind",
        character_config=SimpleNamespace(conf_name="test"),
    )

    app = FastAPI()
    app.include_router(init_product_routes(ctx))

    @app.get("/api/auth/session")
    @app.get("/api/auth/me")
    def auth_session():
        return {"mode": "local_user", "authenticated": True, "user": None}

    dist_dir = ROOT / "frontend-src/dist/web"
    if dist_dir.is_dir():
        from fastapi.responses import FileResponse

        @app.get("/insights")
        def spa_insights():
            return FileResponse(dist_dir / "index.html")

        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="static")

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def run_client_e2e() -> int:
    import httpx
    from playwright.sync_api import sync_playwright

    port = 12394
    base = f"http://127.0.0.1:{port}"
    venv_py = ROOT / ".venv/Scripts/python.exe"

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "blind_pair.sqlite3"
        proc = subprocess.Popen(
            [str(venv_py), str(__file__), "--server", "--db", str(db_path), "--port", str(port)],
            cwd=str(ROOT),
        )
        try:
            with httpx.Client(base_url=base, trust_env=False, timeout=5.0) as client:
                ready = False
                for _ in range(60):
                    try:
                        if client.get("/api/companion/profile").status_code == 200:
                            ready = True
                            break
                    except Exception:
                        time.sleep(0.15)
                assert ready, "Temp server on 12394 did not become ready"

                ui_submitted = False
                with sync_playwright() as p:
                    browser = p.chromium.launch(
                        headless=True,
                        executable_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                    )
                    page = browser.new_page()
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.goto(f"{base}/insights", wait_until="domcontentloaded")
                    try:
                        page.locator(".xp-dim-toggle").first.wait_for(timeout=10000)
                    except Exception:
                        print("PAGE_TEXT:", page.inner_text("body")[:600], "ERRORS:", errors)
                        raise
                    page.locator(".xp-dim-toggle").first.click()
                    page.get_by_text("作为本轮盲评自报提交").click()
                    page.get_by_role("button", name="记下这一刻").click()
                    page.get_by_text("已记录（盲评配对）").wait_for(timeout=5000)
                    ui_submitted = True
                    browser.close()

                paired_list = client.get("/api/companion/paired-reports").json()
                assert len(paired_list) == 1, f"Expected 1 paired report, got {len(paired_list)}"
                first = paired_list[0]
                assert first["turn_id"] == "turn-with-est"
                assert first["pairing_status"] == "paired"
                assert first["pre_fusion_system_scores"] == {"stress": 0.62, "anxiety": 0.45}

                dup_resp = client.post(
                    "/api/companion/paired-reports",
                    json={
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "emotion": {"stress": 0.7},
                        "paired_turn_id": "turn-with-est",
                    },
                )
                assert dup_resp.status_code == 409, f"Expected 409, got {dup_resp.status_code}"

                # Seed Turn 2 WITHOUT system estimate directly in SQLite
                import sqlite3
                conn = sqlite3.connect(db_path)
                conn.execute(
                    "INSERT OR REPLACE INTO companion_items VALUES (?,?,?,?)",
                    (
                        "blind_user",
                        "turn",
                        "turn-no-est",
                        json.dumps(
                            {
                                "id": "turn-no-est",
                                "timestamp": datetime.now(timezone.utc).isoformat(),
                                "final_strategy": "empathize",
                                "sent_segments": [],
                            }
                        ),
                    ),
                )
                conn.commit()
                conn.close()

                miss_resp = client.post(
                    "/api/companion/paired-reports",
                    json={
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "emotion": {"stress": 0.3},
                        "paired_turn_id": "turn-no-est",
                    },
                )
                assert miss_resp.status_code == 201
                miss_data = miss_resp.json()["paired"]
                assert miss_data["pairing_status"] == "missing_system_estimate"

                exported = client.get("/api/companion/export").json()
                paired_export = [
                    r for r in exported.get("paired_reports", []) if r.get("pairing_status") == "paired"
                ]
                diffs = [
                    abs(r["self_report_scores"]["stress"] - r["pre_fusion_system_scores"]["stress"])
                    for r in paired_export
                    if "stress" in r.get("self_report_scores", {})
                    and "stress" in r.get("pre_fusion_system_scores", {})
                ]
                mae_stress = round(sum(diffs) / len(diffs), 4) if diffs else None
                assert len(exported.get("paired_reports", [])) == 2
                assert mae_stress is not None

                summary = {
                    "ui_submitted": ui_submitted,
                    "paired_count": len(exported.get("paired_reports", [])),
                    "duplicate_status_code": dup_resp.status_code,
                    "missing_estimate_status": miss_data["pairing_status"],
                    "recalculated_stress_mae": mae_stress,
                    "first_pair": first,
                }
                out_path = ROOT / "outputs/m8_trial/blind_pairing_verification.json"
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
                print(json.dumps(summary, ensure_ascii=False, indent=2))
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", action="store_true")
    parser.add_argument("--db", default="")
    parser.add_argument("--port", type=int, default=12394)
    args = parser.parse_args()
    if args.server:
        run_server(args.db, args.port)
        return 0
    return run_client_e2e()


if __name__ == "__main__":
    raise SystemExit(main())

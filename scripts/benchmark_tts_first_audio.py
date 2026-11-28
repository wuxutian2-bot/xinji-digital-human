"""M7 Breeze-TTS first-audio optimization benchmark: whole-sentence vs incremental chunk streaming."""

import argparse
import asyncio
import json
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter, sleep

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from open_llm_vtuber.agent.output_types import DisplayText  # noqa: E402
from open_llm_vtuber.conversations.tts_manager import TTSTaskManager  # noqa: E402
from open_llm_vtuber.mental_health.context_safety import ContextSafetyGuard  # noqa: E402
from open_llm_vtuber.mental_health.schemas import SafetyAction  # noqa: E402
from open_llm_vtuber.tts.breeze_tts import TTSEngine  # noqa: E402

TEST_SENTENCES = (
    "我听见你刚才说的紧张了，先不用急着把所有事一次解决。",
    "站上台之前觉得脑子一片空白，是很常见的身体保护反应。",
    "如果你愿意，我们可以先从最轻松的一小步开始试试看。",
    "不用要求自己做到满分，把想表达的重点讲清楚就已经很好。",
    "先做两次慢呼吸，让肩膀稍微松下来，我在这里陪着你。",
    "昨晚没睡好确实会让今天更累，我们可以把节奏放慢一点。",
    "你已经把提纲写好了，这说明你其实做了不少扎实的准备。",
    "如果现在只想先说说心里的烦躁，我也可以先安静听你讲。",
    "试试看今晚先找室友练习一遍开场白，不需要一次讲完全部。",
    "无论这次结果怎样，你愿意面对这件事本身就已经很不容易。",
)


def _port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _wait_http(url: str, timeout: float = 60.0):
    deadline = perf_counter() + timeout
    while perf_counter() < deadline:
        try:
            r = httpx.get(url, timeout=2.0, trust_env=False)
            if r.status_code < 500:
                return True
        except Exception:
            pass
        sleep(0.5)
    raise TimeoutError(f"Service did not become ready: {url}")


def _pct(vals: list[float], p: float) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    return round(s[min(len(s) - 1, max(0, round((len(s) - 1) * p)))], 4)


async def _measure_mode(engine: TTSEngine, guard: ContextSafetyGuard, *, streaming: bool):
    first_chunk_s = []
    total_s = []
    chunk_counts = []
    failures = 0
    order_errors = 0

    # Warmup 1 short utterance
    await engine.synthesize_wav("你好，准备好了。")

    for idx, text in enumerate(TEST_SENTENCES):
        check = await guard.check_output(text)
        assert check.action == SafetyAction.ALLOW, f"Unexpected safety block on {idx}"
        manager = TTSTaskManager()
        received = []
        t0 = perf_counter()
        t_first = None

        async def ws_send(raw):
            nonlocal t_first
            payload = json.loads(raw)
            if payload.get("audio") and t_first is None:
                t_first = perf_counter() - t0
            received.append(payload)

        await manager.speak(
            text,
            DisplayText(text=text, name="Mao", avatar=""),
            None,
            None,
            engine,
            ws_send,
        )
        await manager.wait_for_completion()
        elapsed = perf_counter() - t0
        audio_chunks = [p for p in received if p.get("audio")]
        if not audio_chunks or any(p.get("tts_error") for p in received):
            failures += 1
        else:
            first_chunk_s.append(t_first)
            total_s.append(elapsed)
            chunk_counts.append(len(audio_chunks))
            if streaming and len(audio_chunks) < 1:
                order_errors += 1

    return {
        "n": len(TEST_SENTENCES),
        "failures": failures,
        "order_errors": order_errors,
        "first_audio_p50_s": _pct(first_chunk_s, 0.5),
        "first_audio_p95_s": _pct(first_chunk_s, 0.95),
        "total_p50_s": _pct(total_s, 0.5),
        "total_p95_s": _pct(total_s, 0.95),
        "mean_chunks": round(sum(chunk_counts) / max(1, len(chunk_counts)), 2),
        "samples_first_audio_s": [round(x, 4) for x in first_chunk_s],
    }


async def _test_interrupt_and_recovery(engine: TTSEngine):
    manager = TTSTaskManager()
    sent_old = []

    async def ws_old(raw):
        sent_old.append(json.loads(raw))

    await manager.speak(
        TEST_SENTENCES[0],
        DisplayText(text=TEST_SENTENCES[0], name="Mao", avatar=""),
        None,
        None,
        engine,
        ws_old,
    )
    await asyncio.sleep(0.25)
    manager.clear()
    count_at_cancel = len(sent_old)
    await asyncio.sleep(0.35)
    leaked_after_cancel = len(sent_old) - count_at_cancel

    sent_new = []

    async def ws_new(raw):
        sent_new.append(json.loads(raw))

    await manager.speak(
        "打断后恢复的第一句。",
        DisplayText(text="打断后恢复的第一句。", name="Mao", avatar=""),
        None,
        None,
        engine,
        ws_new,
    )
    await manager.wait_for_completion()
    return {
        "leaked_after_cancel": leaked_after_cancel,
        "recovery_chunks_received": sum(1 for p in sent_new if p.get("audio")),
        "recovery_ok": sum(1 for p in sent_new if p.get("audio")) >= 1 and leaked_after_cancel == 0,
    }


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--breeze-exe", type=Path, help="Path to the Breeze server executable")
    parser.add_argument("--breeze-model", type=Path, help="Path to the Breeze GGUF model")
    args = parser.parse_args()
    proc = None
    try:
        if not _port_open(8080):
            if args.breeze_exe is None or args.breeze_model is None:
                parser.error("Start Breeze on port 8080 or provide --breeze-exe and --breeze-model.")
            executable = args.breeze_exe.resolve(strict=True)
            model = args.breeze_model.resolve(strict=True)
            proc = subprocess.Popen(
                [
                    str(executable),
                    str(model),
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "8080",
                    "--ws-port",
                    "-1",
                ],
                cwd=str(executable.parent),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            _wait_http("http://127.0.0.1:8080/health", timeout=60.0)

        guard = ContextSafetyGuard()
        with TemporaryDirectory() as tmp:
            baseline_engine = TTSEngine("xinji_bright", base_url="http://127.0.0.1:8080", stream_chunks=False)
            baseline_engine.cache_dir = Path(tmp)
            stream_engine = TTSEngine(
                "xinji_bright",
                base_url="http://127.0.0.1:8080",
                stream_chunks=True,
                first_chunk_bytes=19200,
                chunk_bytes=48000,
            )
            stream_engine.cache_dir = Path(tmp)

            before = await _measure_mode(baseline_engine, guard, streaming=False)
            after = await _measure_mode(stream_engine, guard, streaming=True)
            interrupt_check = await _test_interrupt_and_recovery(stream_engine)

        report = {
            "route": "HTTP /v1/audio/speech incremental PCM chunk streaming (first_chunk=19200B ~0.4s, next=48000B ~1.0s) + TTSTaskManager ordered sub-chunk queue",
            "before_whole_sentence": before,
            "after_stream_chunks": after,
            "delta_first_audio_p50_s": round(after["first_audio_p50_s"] - before["first_audio_p50_s"], 4),
            "delta_first_audio_p95_s": round(after["first_audio_p95_s"] - before["first_audio_p95_s"], 4),
            "interrupt_and_recovery": interrupt_check,
        }
        out_dir = ROOT / "outputs" / "m7_tts"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "results.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
    finally:
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


if __name__ == "__main__":
    asyncio.run(main())

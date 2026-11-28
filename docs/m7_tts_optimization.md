# M7｜Breeze-TTS 首声优化与前后对照报告

日期：2026-11-28｜实现文件：[breeze_tts.py](../src/open_llm_vtuber/tts/breeze_tts.py)、[tts_manager.py](../src/open_llm_vtuber/conversations/tts_manager.py)
复现：先在本机 8080 端口启动 Breeze 服务，再运行 `.\.venv\Scripts\python.exe scripts/benchmark_tts_first_audio.py`。也可传入 `--breeze-exe` 和 `--breeze-model` 由脚本启动服务。
原始数据：`outputs/m7_tts/results.json`｜图表：`outputs/m7_tts/fig_m7_tts_comparison.png`

## 1. 采用的技术路线

经实测验证，`breeze-server.exe` 的 `/v1/audio/speech` 接口支持边推理边增量输出 24kHz s16le PCM 字节流。我们在 `TTSEngine` 新增 `async_stream_wav_chunks(...)`（首块 `19,200` 字节 ≈ `0.40 s` 音频即封装 WAV 下发，后续块 `48,000` 字节 ≈ `1.0 s`，严格偶数采样对齐），并在 `TTSTaskManager` 实现支持 `(sequence_number, chunk_index, is_last)` 的有序子块下发队列与尾块静音容错，同时在 `clear()` 时立即取消在途 HTTP 流并在 409 释放窗口内指数退避重试。

## 2. 同输入与同安全检查前后对照（`n = 10` 句，RTX 5060 8GB）

| 指标 | 优化前（整句阻塞） | 优化后（增量流式分块） | 变化差值 |
|---|---:|---:|---:|
| **服务端首包到达（标准中位数）** | `16.6893 s` | **`7.1158 s`** | **`-9.5735 s`（`-57.4%`）** |
| **服务端首包到达（分位口径 p50）** | `16.1404 s` | **`7.1146 s`** | **`-9.0258 s`（`-55.9%`）** |
| **服务端首包到达 p95** | `19.5441 s` | **`7.1717 s`** | **`-12.3724 s`（`-63.3%`）** |
| **真实 Chrome 浏览器 `play_start` p50** | — | **`8.4535 s`** | 含 WS 传输、前端解码与 Live2D 驱动（`browser_e2e_results.json`） |
| 整句总耗时 p50 / p95 | `16.1404 s` / `19.5442 s` | `16.6077 s` / `19.6795 s` | 几乎无额外开销 |
| 平均下发块数 / 失败样本 / 乱序 | `1.0` / `0` / `0` | `5.4` / `0` / `0` | 全量成功有序 |

## 3. 打断、取消与恢复专项实测

- **中途打断与旧音频取消**：`manager.clear()` 后残留泄露块数 **`0`**；且已修复流式分块中途报错时的尾块死锁风险（`test_tts_manager_midstream_error_does_not_deadlock` 验证）。
- **下一轮恢复**：针对打断后 Breeze 单槽释放窗口的 409 重试（最多 6 次、最大退避 `1.5 s`）实测恢复成功（收到 **`3`** 个有序新音频块，`recovery_ok = true`）；真实 Chrome 浏览器端到端打断也已记录 `interrupted` 事件并成功恢复下一轮播放（`10.3725 s`）。

# M5｜声学副语言与跨模态澄清评测报告

日期：2026-11-28｜评测集：[acoustic_multimodal_cases_v1.json](../tests/fixtures/acoustic_multimodal_cases_v1.json)（`n = 45`，固定文本 × 声学/视觉/噪声/疲劳/否定/转述/缺失模态反例）
复现命令：`.\.venv\Scripts\python.exe scripts/evaluate_acoustic_clarification.py`
原始数据：`outputs/m5_acoustic/results.json`

## 1. 三组受控对照结果

| 实验组 | 有效澄清命中 (`n=15`) | 有效澄清率 | 错误追问命中 (`n=30` 反例) | 错误追问率 | 说明 |
|---|---:|---:|---:|---:|---|
| `text_only`（纯文本） | `0` | `0.0%` | `0` | `0.0%` | 安抚口语在纯文本下无法识别潜在情绪 |
| `text_plus_acoustic`（文本 + 声学） | `11` | `73.33%` | `0` | `0.0%` | 悲伤/哭腔 + 停顿/慢语速触发温和澄清 |
| **`text_plus_acoustic_plus_visual`** | **`15`** | **`100.0%`** | **`0`** | **`0.0%`** | 本地视觉线索（低头/回避/低能量）补足中性声学下的澄清 |

- **反例拦截**：纯疲劳慢语速（`4/4`）、BGM/噪声/笑声（`6/6`）、转述/否定句（`6/6`）、缺失模态（`4/4`）全部被拦截，误追问率为 **`0/30 (0.0%)`**。
- **真实 Agent 入口接线核验**：已将 `visual_cue`（未开启/未授权摄像头时保持 `None`）及 `multimodal_nudge_enabled`（默认 `False`）接入 `MentalHealthAgent` 主对话入口，经 `MentalHealthAgent.chat()` 全量复测 `45` 例，`tp = 15/15`、`fp = 0/30` 与独立评测完全一致。
- **有上限当轮状态微调（默认关闭）**：在 `15` 例配对子集上，开启 `apply_bounded_multimodal_nudge(..., enabled=True, max_delta=0.10)` 后 MAE 从 `0.1853` 降至 `0.0933`；因真实样本尚待收集，默认保持 `enabled=False`，仅保留已验证的**温和交互澄清**用途，且声学与视觉线索**绝不单独触发风险升级**。

## 2. 正反演示素材对照

- **正例**：输入「我没事」+ 声学 `sad, pause=0.90s, rate_ratio=0.65` → 触发温和澄清：「好，我听到了。你想安静一会儿，还是希望我陪你聊聊？」
- **反例**：输入「朋友跟我说我没事」+ 声学 `sad, pause=0.90s, rate_ratio=0.60` + `gaze_averted` → **不触发**（转述句拦截，避免越界追问）。

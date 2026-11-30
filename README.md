# 心迹——基于长期心理状态建模与多智能体决策的智能数字人

心迹面向成年人日常心理陪伴，构建融合长期心理状态建模、多智能体协同决策与 Live2D 数字人表达的智能支持原型。本项目为非诊断性支持工具，不替代专业心理咨询或医疗服务。

项目持续探索长期状态追踪、个性化支持与自然交互，提供前后端源码、配置模板、评测工具和开发文档。

**[在线体验心迹](https://xinji202611.cc/)**

## 核心链路

```
文字/语音输入 → Safety 前置检查 → Intent 诉求识别 → 心理状态估计 + 长期状态读取
→ Decision 结构化决策 → Coordinator 诉求优先协调 → ORPO 对话模型
→ Safety 后置检查 → 状态写入 → TTS / Live2D 表达
```

- 安全门：高风险输入直接进入固定危机支持路径，不调用模型。
- 诉求优先协调：用户拒绝建议、请求建议、给出负反馈时，协调器改写决策提议并记录原因码。
- 长期状态：SQLite 存储，系统估计 / 用户自报 / 用户纠正分层汇总；支持 daily_v2、daily_v3 加权估计及可选 Kalman 多源融合、区间展示与变化提示。
- 个性化支持：记录个人经历、用户确认的行动与反馈，支持干预前后记录、策略自适应与决策过程回放。
- 状态与诉求识别：提供规则、LLM 和本地 ONNX 估计器，以及训练、评测和公开基准脚本；模型文件与相关数据需另行准备。
- 数字人交互：语音识别、播放打断、点头与注视反馈；可单独开启本地视觉倾听，摄像头画面仅在浏览器处理，视觉观测只影响当轮动画。
- 对话模型：Qwen3-4B + SFT / ORPO QLoRA 适配器，经 LLaMA-Factory 提供 OpenAI 兼容接口。

## 目录

| 路径 | 内容 |
| --- | --- |
| `src/open_llm_vtuber/mental_health/` | 安全、诉求、状态、决策、协调、长期记忆等核心模块 |
| `src/open_llm_vtuber/agent/agents/mental_health_agent.py` | 心理支持智能体主流程 |
| `scripts/` | 服务启动、评测、回放、消融与记忆管理脚本 |
| `tests/` | 回归测试与固定场景用例 |
| `docs/` | 设计、运行与各阶段结果说明 |
| `config_templates/` | 配置模板（含 ORPO/SFT/Decision 服务模板） |
| `frontend-src/` | 前端源码、界面资源、趋势图、倾听动画与本地视觉交互 |

## 开发文档

- [产品功能与运行入口](docs/companion_product.md)
- [运行与验证说明](docs/mental_health_runtime.md)
- [公网部署说明](deploy/vps/README.md)
- [daily_v3 长期状态](docs/mental_health_daily_v3.md) · [Kalman 多源状态估计](docs/mental_health_daily_v3_kalman.md)
- [ONNX 状态与诉求估计评测](docs/mental_health_state_intent_onnx_eval.md)
- [倾听动作与本地视觉交互](docs/plans/2026-11-27-listening-feedback.md)

## 运行

详见 [docs/mental_health_runtime.md](docs/mental_health_runtime.md)。简要步骤：

1. 在项目虚拟环境中安装后端依赖：`pip install -r requirements.txt`。
2. 在 `frontend-src` 目录执行 `npm ci` 和 `npm run build:web`，构建当前心迹界面。
3. 复制 `config_templates/conf.ZH.default.yaml` 为 `conf.yaml`，设置 `system_config.frontend_dir: frontend-src/dist/web`，按模板填写模型服务地址与密钥。
4. 准备对话模型服务。例如用 LLaMA-Factory 加载 Qwen3-4B 基座与 ORPO 适配器（`config_templates/mental_health_orpo_api.yaml`）；按所选语音引擎另行准备模型或服务配置。
5. 回到仓库根目录，运行 `python run_server.py`，打开 http://localhost:12393 。

如需使用上游备用界面，可执行 `git submodule update --init frontend` 并将 `frontend_dir` 设为 `frontend`。

测试：`python -m pytest tests`

Breeze-TTS-2 接入、固定音色与声音设置见 [本机语音说明](docs/breeze_voice.md)。使用 BreezeBlue 模型权重时须遵守其非商用许可。

## 未包含的内容

大语言模型、语音模型和状态估计器的权重与适配器、本机配置、运行日志与评测原始输出、用户对话记录与记忆数据库均未上传。前端本地视觉倾听所需的 Face Landmarker 资源随前端源码提供。

## 致谢与许可

本项目基于 [Open-LLM-VTuber](https://github.com/Open-LLM-VTuber/Open-LLM-VTuber) 二次开发，原项目说明见 [README.Open-LLM-VTuber.md](README.Open-LLM-VTuber.md)。代码遵循原项目 [MIT License](LICENSE)；Live2D 模型与 Cubism SDK 遵循 [LICENSE-Live2D.md](LICENSE-Live2D.md) 及其各自许可。

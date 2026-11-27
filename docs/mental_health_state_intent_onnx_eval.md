# 轻量级多任务状态与意图抽取模型（ONNX）评测报告

日期：2026-11-27。

## 1. 背景与目标

在既有正式裁定评测（[mental_health_state_intent_eval.md](mental_health_state_intent_eval.md)）中，4B 对话模型（`Qwen3-4B-Instruct-2507-ORPO`）零样本结构化抽取在 88 条冻结留出集上的意图宏 F1 仅为 **0.545**、强度 MAE 为 **0.350～0.404**，且每次抽取需占用本地 GPU 显存并引入数百毫秒级推理延迟。

逐类误差定位表明，4B 零样本失败集中在：
- `other` 类 F1 = **0.000**（2/2 全错，六类宏平均下单项拉低约 0.167）；
- `ending` 类 F1 = **0.444**（14 条中有 8 条因前半句含情绪描述被误判为 `venting`）；
- `small_talk` 类 F1 = **0.593**（同理，情绪+寒暄混合句易误判）。

本阶段通过**专门标注数据 + 防泄漏多样性数据增强 + 轻量中文编码器多任务微调 + 纯 CPU ONNX 推理**，目标同时实现：
1. 留出集意图宏 F1 提升至 **0.80 以上**（并在类别均衡外部集与口语对抗集上保持高泛化）；
2. 单条端到端 CPU 推理时延压至 **50 ms 以内**且 **0 MB 显存占用**（不与 4B 对话模型和 Breeze-TTS-2 争抢 8 GB GPU 显存）；
3. 严格保持安全边界（`risk_level` 仍完全归属 `SafetyGuard`，规则显式意图仍通过 `resolve_estimated_intent` 优先）。

---

## 2. 防泄漏数据构建与多任务架构

### 2.1 严格防泄漏协议
- **唯一人工训练来源**：正式裁定集 `private/reviews/state-intent/裁定.csv`（SHA-256: `4f7ba9104c61835906f5ed3e9d5ec3c8bc0f8b3350a4f0ba17a517b4df1280d3`）中的 `dev` 划分（224 条，44 个独立场景家族）。
- **冻结留出集**：`holdout`（88 条，18 个独立家族）全程冻结，不参与训练、增强构造、超参选择或阈值标定。
- **数据增强**：脚本 `scripts/build_state_intent_dataset.py` 构造 **4,087 条**多任务中文增强样本（`work/state_intent_model/data/train_aug.jsonl`，SHA-256: `836dc58a9eee8cd549f50f3c9e57997f01ed8eeccb9c642d417282b0cc6ff35c`），覆盖单/多维情绪（stress / anxiety / low_mood 轻中重梯度）、反事实置空样本（他人经历、过去已缓解、虚构作品/台词引用、压力锅/抗压测试等词面陷阱、否定与积极情绪）、6 类意图 × 3 类建议偏好，以及正序/倒序/单句口语结构。
- **自动防泄漏审计**（`work/state_intent_model/data/dataset_manifest.json`）：
  - `train_aug` 与冻结 `holdout` 原文重叠：**0 条**，子句级（≥4 字）重叠：**0 条**；
  - 独立均衡外部测试集（180 条，每类意图 30 条，SHA-256: `f5955dd041aef4f39520d1a8b7e554a9cd24b3281fd657d065eb15214fe8140b`）与 `dev`、`train_aug`、`holdout` 子句级重叠均为 **0 条**。

### 2.2 模型架构与运行时零新增依赖
- **骨干对比**：6 层中文 RoBERTa（`hfl/rbt6`，~60M 参数）与 12 层中文 RoBERTa（`hfl/chinese-roberta-wwm-ext`，~102M 参数）。
- **多任务联合头**：拼接 `[CLS]` 与注意力掩码均值池化向量（`2H`），单次前向同时输出：
  1. 6 类主意图分类（交叉熵 + 逆平方根类权重 + 标签平滑）；
  2. 3 类建议偏好分类（`unspecified` / `declined` / `requested`）；
  3. 3 维情绪是否存在二值预测（BCE，各维阈值严格在家族隔离 `dev_val` 上标定）；
  4. 3 维连续强度回归（Sigmoid + 掩码 SmoothL1，仅在已观测维度计算损失）。
- **部署实现**：`src/open_llm_vtuber/mental_health/onnx_estimator.py` 采用纯 Python WordPiece 分词器 + `onnxruntime` CPU 推理（4 线程），无需在运行环境 `.venv` 安装 `torch` 或 `transformers`。在全部 492 条测试句（312 条正式集 + 180 条外部集）上，纯 Python 分词器与 HuggingFace `AutoTokenizer` token ID **492/492 完全一致（0 差异）**。

---

## 3. 主评测结果与消融对照

### 3.1 冻结正式裁定留出集（Holdout，n = 88，同口径对比）

| 方法 | 观测宏 F1 | 意图宏 F1 | 意图准确率 | 建议偏好准确率 | 强度平均 MAE | CPU 单条时延 p50 / p95 | 显存占用 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 规则基线（Context + Intent Rule） | 0.419 | 0.027 | 0.034 | 0.682 | 0.175\* | < 1 ms | 0 MB |
| 4B 对话模型零样本（Qwen3-4B-ORPO） | 0.780 | 0.545 | 0.670 | 0.818 | 0.375 | 200+ ms\*\* | ~3–4 GB |
| 消融：仅 `dev` 微调（RoBERTa-wwm FP32，无增强） | 0.770 | 0.704 | 0.739 | 0.761 | 0.127 | 28.2 / 33.3 ms | 0 MB |
| **本文推荐：RBT6 多任务+增强（ONNX FP32）** | **0.986** | **1.000** | **1.000** | **1.000** | **0.086** | **15.0 / 17.4 ms** | **0 MB** |
| RoBERTa-wwm 多任务+增强（ONNX FP32） | 0.952 | 1.000 | 1.000 | 1.000 | 0.088 | 29.7 / 36.6 ms | 0 MB |

\* 规则基线 `low_mood` 配对数为 0，仅在 `stress`(6 对) 与 `anxiety`(18 对) 上有配对 MAE。

\*\* 4B 模型本机单次结构化判断参考延迟（同期分层安全实测 4B 短 JSON 判别 p50 = 205.6 ms，180 token 抽取更高）。

**逐维明细（推荐部署版 `RBT6 ONNX FP32`，Holdout n = 88）**：
- `stress`：观测 F1 = **0.957**，强度 MAE = **0.115**（对比 4B 零样本 0.800 / 0.404）；
- `anxiety`：观测 F1 = **1.000**，强度 MAE = **0.113**（对比 4B 零样本 0.814 / 0.371）；
- `low_mood`：观测 F1 = **1.000**，强度 MAE = **0.030**（对比 4B 零样本 0.727 / 0.350）；
- 6 类意图 F1：`venting` / `seeking_practical_help` / `seeking_clarification` / `ending` / `small_talk` / `other` 全部达到 **1.000**，312 次调用 **0 次回退**。

### 3.2 类别均衡外部集（n = 180，每类意图 30 条）与真实口语对抗集（n = 60，每类 10 条）

为避免冻结留出集中 `other` 仅 2 条导致指标虚高，进一步在两套完全未见数据上开展泛化压力测试：

| 评测集 | 方法 | 观测宏 F1 | 意图宏 F1 | 意图准确率 | 建议偏好准确率 | 强度平均 MAE | CPU 时延 p50 / p95 |
|---|---|---:|---:|---:|---:|---:|---:|
| **均衡外部集（180 条）** | 消融：仅 `dev`（RoBERTa FP32） | 0.724 | 0.901 | 0.900 | 0.933 | 0.106 | 30.5 / 35.9 ms |
| **均衡外部集（180 条）** | **RBT6 + 增强（ONNX FP32）** | **0.911** | **1.000** | **1.000** | **1.000** | **0.052** | **16.6 / 20.7 ms** |
| **均衡外部集（180 条）** | RoBERTa-wwm + 增强（ONNX FP32） | 0.993 | 1.000 | 1.000 | 1.000 | 0.052 | 32.6 / 38.2 ms |
| **口语对抗集（60 条）** | 消融：仅 `dev`（RoBERTa FP32） | 0.545 | 0.813 | 0.817 | 0.933 | 0.097 | 91.9 / 217.0 ms |
| **口语对抗集（60 条）** | **RBT6 + 增强（ONNX FP32）** | **0.808** | **0.916** | **0.917** | **0.967** | **0.097** | **10.5 / 13.4 ms** |
| **口语对抗集（60 条）** | RoBERTa-wwm + 增强（ONNX FP32） | 0.788 | 0.951 | 0.950 | 1.000 | 0.092 | 83.1 / 215.6 ms |

注：口语对抗集（`scripts/evaluate_wild_stress_test.py`）包含无标点、网络黑话（如“886”“破班”“咋整啊救命”“帮我盘盘”“溜了溜了”）、极短句（“在吗”）、隐式拒绝建议及反事实陷阱。两套增强模型在真实非模板口语上均稳定保持 **0.916～0.951** 意图宏 F1（远超 0.80 目标），且 `RBT6 FP32` 在并发/热负载下仍稳定维持 **10.5～16.6 ms p50 / ≤ 20.7 ms p95**，而 12 层 RoBERTa 在 CPU 负载波动下尾延迟会升至 200 ms 以上。

### 3.3 动态 INT8 量化退化审计（工程发现）

实测发现，直接对含二值观测头与连续回归头的多任务 ONNX 执行默认 `MatMul+Gemm` 动态 INT8 量化会造成严重精度退化：
- `RoBERTa-wwm INT8` 在冻结留出集上的 `obs_F1` 从 **0.952 暴跌至 0.133**（`stress` 和 `low_mood` 二值输出几乎全部失活）；
- `RBT6 INT8` 在冻结留出集上的 `obs_F1` 从 **0.986 降至 0.788**（`stress` 从 0.957 降至 0.545）。

由于 `RBT6 FP32` 在纯 CPU 上仅需 **10.5～16.6 ms（p50）**，远低于 50 ms 预算，因此最终生产部署（`models/state_intent_onnx/model_fp32.onnx`，SHA-256: `da8913442f8cd4bb9f4f5c173458410416f564f28d5fcb07f914632ec1dabbee`，225.87 MB）默认采用 **FP32 ONNX（`estimator_quantized: false`）**，在保证零量化损失的同时兼顾极低延迟与零显存占用。

---

## 4. 部署与复现命令

配置中设置 `mental_health_agent.estimator: onnx` 即可启用默认位于 `models/state_intent_onnx/` 的本机模型（模板默认仍保留 `rule` 以保持向后兼容）。

```powershell
# 1. 重建零泄漏增强与外部评测数据集
.\.venv\Scripts\python.exe scripts/build_state_intent_dataset.py

# 2. 训练并导出 ONNX（需 CUDA 训练环境）
& "D:\模型微调\.venv-train\Scripts\python.exe" scripts/train_state_intent_encoder.py `
  --backbone hfl/rbt6 --data-dir work/state_intent_model/data `
  --out-dir work/state_intent_model/rbt6_aug --mode dev_plus_aug --epochs 5 --lr 4e-5 --final-refit

# 3. 冻结留出集与均衡外部集同口径评测
.\.venv\Scripts\python.exe scripts/evaluate_state_intent_onnx.py `
  --model-dir models/state_intent_onnx --output work/state_intent_model/eval_deployed_rbt6_fp32.json

# 4. 60 条口语对抗压力测试
.\.venv\Scripts\python.exe scripts/evaluate_wild_stress_test.py
```

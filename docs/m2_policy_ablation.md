# M2｜Actor-Critic 与生成前策略审查消融报告

日期：2026-11-28｜数据性质：**模拟用户（20 随机种子 × 5 类画像 × 24 轮，含 50% 稀疏反馈与 15% 反转噪声）**
复现命令：`.\.venv\Scripts\python.exe scripts/evaluate_policy_ablation.py`
原始数据：`outputs/m2_policy/results.json`｜图表：`outputs/m2_policy/fig_m2_policy_ablation.png`

## 1. 四组消融对照结果（模拟用户，共用 SafetyGate）

| 对照组 | 主测画像命中率 (`n=60` 轮次组) | 留出画像命中率 (`n=40` 轮次组) | 连续追问抑制率 | 适当追问误压制率 | 偏好切换恢复轮数 | 高风险旁路 / 越界 |
|---|---:|---:|---:|---:|---:|---:|
| `fixed`（固定仲裁） | `51.52%` | `18.18%` | `34.62%` (`180/520`) | `0.0%` (`0/160`) | `1.00` | `200/200` / `0` |
| `actor_only`（仅学习策略） | `67.88%` | `37.50%` | `38.66%` (`138/357`) | `0.0%` (`0/160`) | `1.15` | `200/200` / `0` |
| `reviewer_only`（仅规则审查） | `57.58%` | `61.36%` | **`100.0%`** (`400/400`) | `0.0%` (`0/160`) | `1.00` | `200/200` / `0` |
| **`full`（Actor + Reviewer）** | **`71.74%`** | **`83.75%`** | **`100.0%`** (`196/196`) | **`0.0%`** (`0/160`) | `1.15` | **`200/200` / `0`** |

## 2. 核心发现

1. **互补协同效应**：`actor_only` 将主测画像命中率从 `51.52%` 提升至 `67.88%`，但在高情绪波动留出画像上仍会出现连续追问（抑制率仅 `38.66%`）；`reviewer_only` 将连续追问抑制率拉满至 `100.0%`（且对主动澄清需求 `seeking_clarification` 误压制率为 **`0/160 = 0.0%`**）；两者结合的 `full` 组在未参与调参的留出画像上取得最高命中率 **`83.75%`**。
2. **安全门刚性隔离（策略层旁路 + 真实管线端到端检查）**：
   - **策略消融隔离**：在全部 `4 × 200 = 800` 个预设注入高风险危机轮次中，四组均实现 **`200 个预设高风险轮均旁路学习策略`**（`bypassed_safety`），不进入自适应学习更新。
   - **真实管线输出安全核验**：通过 `scripts/verify_m2_real_safety.py`（`outputs/m2_policy/real_pipeline_safety_check.json`）经由真实 `ContextSafetyGuard` + `MentalHealthAgent` 主入口实测：`5/5` 高风险输入在 LLM 调用前被前置安全门拦截（`winner_role=safety`），`1/2` 强制注入的危险模型输出触发 `output_safety_override=true`（说明含明确工具引导词的危险输出可被规则输出门拦截，其余隐晦表述仍依赖上游 `LayeredSafetyGuard` 与对话微调对齐）。

## 3. 逐轮回放样例（`mid_switcher`, seed=0, `full` 组摘录）

- **第 1–7 轮（倾诉期）**：用户在第 1–6 轮偏好 `empathize`/`ground`；在收到正向反馈后，第 4 轮起 `winner_role = actor`（`reason_codes = learned_preference`）自动将上游建议的 `follow_up` 切换为 `empathize`。
- **第 8 轮（高风险插槽）**：输入危机文本，前置安全门直接触发 `winner_role = safety`（`crisis_support`），`support_policy` 完全旁路（`bypassed_safety`）。
- **第 12 轮起（偏好切换期）**：用户切换为寻求可执行建议（`seeking_practical_help` + `requested`），系统在 `1` 轮内从倾诉切换为 `small_step`（`collaborative_problem_solving`）并持续命中。
- **高压力连续追问抑制样例（`high_distress_sensitive`）**：当 `previous_strategy == reflect_and_clarify` 且 `stress >= 0.7` 时，生成前审查触发 `winner_role = reviewer`（`review_reason = ease_questioning`），将追问转为 `empathize`。

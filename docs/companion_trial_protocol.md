# 成年参与者受控试用协议（第 2 版）

状态：待组织真实参与（当前 `private/trials/study.json` 为 10 个占位、实际到访 0 人）。本文件是执行与验收规范，不是已完成的效果报告。目标规模为 **15–30 位成年志愿者**，观察窗口 **7–14 天**，以每位参与者的**首次有效使用日**为第 0 天起点。

## 1. 准入、知情同意与隐私边界

1. **成年人与独立同意**：仅限年满 18 周岁的成年人自愿参与。成年确认（`adult_confirmed`）、参与同意（`consent`）、对话原文保留（`retain_conversation`）、云端模型处理授权（`allow_cloud_processing`）四项分开确认、独立开关。
2. **云端处理范围与本地排队**：
   - 未勾选 `allow_cloud_processing` 时，系统绝不将用户对话外发至 DeepSeek 等云端模型或 Edge TTS；若本机算力离线或并发已满，提示“本地服务繁忙或暂未开启，可本地排队或稍后重试”。
   - 无论是否同意云端处理，高风险危机输入一律在本地前置安全门拦截并给出固定安全支持响应，不外发外部 API。
3. **退出与彻底删除**：参与者可随时撤回同意、跳过任意任务或要求退出；删除档案时同步清理对应 SQLite 记录、对话历史与自定义音色，统计中诚实记录退出人数（`withdrawn`）。
4. **合成与真人严格隔离**：合成演练档案（`synthetic: true`）保存在 `work/m8_rehearsal/`，严禁混入 `private/trials/study.json` 真人档案。

## 2. 量表与计分规则

1. **保留三项心迹体验题**（1～5 分，允许缺答为 `null`）：
   - 被理解感：这次交流让我觉得自己的意思被理解了。
   - 偏好被尊重：系统尊重了我想倾诉、梳理或求助的选择。
   - 记忆控制感：我知道系统记下了什么，也能控制纠正或删除。
2. **新增标准十题 SUS（System Usability Scale）**：
   - 10 题均采用 1（非常不同意）～ 5（非常同意）评分，于首次完成核心任务后及第 7/14 天回访时回收（记录回收时间）。
   - **计分公式**：奇数题（Q01, Q03, Q05, Q07, Q09）计 `x - 1`，偶数题（Q02, Q04, Q06, Q08, Q10）计 `5 - x`，十题之和乘以 `2.5` 得 `0～100` 分。
   - **缺答处理**：任一题缺失时，该份 SUS 不计入均值分母（`incomplete_excluded + 1`），**绝不填补均值或零值**，并在汇总中同时报告完整有效份数 `complete_n` 与缺失份数 `missing_n`。

## 3. 留存口径（第 7 天与第 14 天）

- **第 7 天留存**：仅统计在汇总时点已到达 `first_visit_date + 7 天` 观察窗的首次使用者作为分母（`day7_due`），在窗口内完成回访者计入分子（`day7_returned`）。同时报告 `numerator / denominator` 与回访窗口。
- **第 14 天留存**：同理，仅统计已到达 `first_visit_date + 14 天` 的参与者为分母（`day14_due`），完成回访者为分子（`day14_returned`）。未到期者不计入分母，不提前折算。

## 4. 盲态系统-自报配对采集

1. 通过 `POST /api/companion/paired-reports` 采集配对记录：系统先固化当次带**时间戳、模型版本、维度与融合前原始系统估计（`pre_fusion_system_scores`）**的快照，再由参与者独立提交自报分数（`0～1` 内部量纲，界面 0～10）。
2. **盲态原则**：在收集自报前，界面不向参与者展示当次系统估计值，避免锚定偏差；保留融合前原始系统分数以便后续校准分析。
3. 参与调参或规则验证的内部人员记录不得计入最终验证集。

## 5. 本机预试、版本冻结与变更记录

1. 正式启动前，先在本机用合成档案走通“倾诉—调整偏好—保存行动—纠正记录—回访”全流程，并用少量成年志愿者本机预试，修复阻断问题后冻结正式试用版本标识（写入 `study.json` 的 `version`）。
2. 试用期间如确需修复缺陷，必须在 `verification_note` 与证据表中记录版本变更及受影响的参与批次（`version_batch`）。

## 6. 统一任务与数据汇总命令

核心任务（倾诉、切换求助、纠正记录、保存行动、打断并恢复）及汇总命令：

```powershell
# 1. 使用合成演练档案验证 SUS、留存与配对误差复算逻辑
.\.venv\Scripts\python.exe scripts/trial_evidence.py rehearse --file work/m8_rehearsal/synthetic_rehearsal.json

# 2. 准备正式空白档案（仅在需要重新初始化时）
.\.venv\Scripts\python.exe scripts/trial_evidence.py prepare --file private/trials/study.json --count 15 --version companion-2026-11-28

# 3. 汇总真实观察（不推算缺失值）
.\.venv\Scripts\python.exe scripts/trial_evidence.py summarize --file private/trials/study.json --output outputs/m8_trial/trial-summary.json
```

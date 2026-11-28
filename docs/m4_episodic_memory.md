# M4｜个人情景记忆与跨会话主动召回报告

日期：2026-11-28｜实现文件：[episodic_memory.py](../src/open_llm_vtuber/mental_health/episodic_memory.py)、[companion_store.py](../src/open_llm_vtuber/mental_health/companion_store.py)、[product_routes.py](../src/open_llm_vtuber/mental_health/product_routes.py)、[InsightsPage.tsx](../frontend-src/src/renderer/src/pages/InsightsPage.tsx)
复现命令：`.\.venv\Scripts\python.exe scripts/verify_episodic_memory.py`
原始结果：`outputs/m4_memory/results.json`

## 1. 机制与隔离设计

- **结构化存储与动态核验**：在 `CompanionStore`（按 `user_id` 强隔离）中存储事件摘要、本人原话、待确认认知模式、情绪维度、应对方式及来源（`provenance`）。前后自报分差仅在关联的 `states` 真实记录均存在时动态计算，删除或修改关联记录后自动更新或置空。
- **相关性门控召回**：结合场景匹配、字符双字组重合度与观测维度交集打分（阈值 `relevance >= 0.28` 且 `shared_bigrams >= 2`），低相关事件严格跳过不注入。
- **可查看与删改**：提供 `/api/companion/episodes`（GET/POST/PATCH/DELETE）与前端「我的心迹 → 历史明细 → 个人情景记忆」查看、纠正和删除入口，并纳入 `/api/companion/export`。

## 2. 五步连续验收与标注召回结果

| 验收项 | 结果 | 说明 |
|---|---|---|
| 1. 跨会话命中 | **PASS (`true`)** | 会话 1 保存「课堂展示上台发言紧张忘词」与真实前后分差 `-3.0`（8→5），会话 2 主动召回并注入来源 |
| 2. 相似/无关跳过 | **PASS (`true`)** | 日常无关语句未达相关性阈值，召回列表为空 `0` |
| 3. 纠正后更新 | **PASS (`true`)** | 用户修改应对方式为「先写三行提纲再练习」后，下一轮引用同步更新 |
| 4. 删除后失效 | **PASS (`true`)** | 删除记忆后，下一轮立即不再召回（`recalled_episodes = []`） |
| 5. 跨账户隔离 | **PASS (`true`)** | `user-b` 对相同触发词无法召回 `user-a` 的任何情景记忆 |
| **24 例标注召回集** | **12/12 命中, 0 误召回** | Precision = **`1.000`** (`12/12`)，Recall = **`1.000`** (`12/12`)，12 条无关负例全部正确跳过 |

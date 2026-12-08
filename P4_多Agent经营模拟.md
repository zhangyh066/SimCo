# P4 · 多 Agent 经营模拟（人智协同决策）—— Agent 产品文档

> **给 Agent 的任务说明**：你是资深 Python 工程师兼 Agent 应用工程师。请按本文档实现一个可本地运行的多 Agent 经营模拟 MVP：多个角色 Agent 在模拟的经营环境中按轮次决策，通过 SQL 工具查询数据库，由裁判程序结算经营结果并产出对比报告。不要扩展范围；未规定细节按【补充设定】处理并记录在 README 的"实现决策"一节。LLM 走 OpenAI 兼容接口（环境变量同前），`temperature=0`，所有调用缓存。

---

## 0. 来源与边界

【简历依据】
- 基于多 Agent 协同工作流搭建覆盖市场、采购、仓库的模拟企业决策链路，将单次方案生成时间从 18 分钟压缩至 45 秒。
- 针对不同角色设计专用 Prompt 模板，强制注入业务规则（物料消耗公式、运费计算等），确保 AI 输出符合经营逻辑，消除手工计算错误。
- 配置 Agent 通过 SQL 实时查询数据库，实现动态经营决策，帮助模拟企业净资产提升 12.4%，保持零违约记录——完整实践了"数据提取→AI 建模→策略输出"的商业分析闭环。

【补充设定】
- 用 LangGraph 实现（便于版本管理与测试）；若想同时保留一个 Dify 版本，可作为可选前端。
- 经营规则参考"沙盘模拟"类商赛：市场、采购、仓库三个 Agent + 一个裁判（环境）；具体数值规则由本文档定义，**不要**照搬任何现成数字，以自测为准。
- 项目名建议 `SimCo` / `AgentSandTable`。

---

## 1. 背景与目标

**用户**：商赛训练者、业务分析初学者，以及想演示"多 Agent 分工 + 业务规则约束 + 工具调用"的人（你）。
**原有做法**：沙盘商赛中由人手工计算物料、运费、库存和定价，一轮决策常需十几分钟，且容易算错。
**目标**：三个角色 Agent 在每一轮读取数据库（通过 SQL 工具）做出决策，裁判按规则结算，跑完 N 轮后输出经营结果；与"单人 Agent 一次出全套方案"的基线对比，衡量速度与经营指标。
**非目标**：不做图形化沙盘、不做多人联机、不做真实企业数据。

## 2. 角色与环境

| 角色 | 职责 | 决策输出（JSON） |
|---|---|---|
| 市场 Agent | 根据需求、库存、竞品价格决定各产品的定价与广告投入 | `pricing[{product_id, price}], ad_spend` |
| 采购 Agent | 根据生产计划与库存决定原材料采购量与供应商 | `purchase[{material_id, supplier_id, qty}]` |
| 仓库 Agent | 根据到货、生产、销售计划决定入库/出库/生产排程 | `production[{product_id, qty}], shipments[]` |
| 裁判（纯程序） | 结算需求、成本、交付、违约，更新数据库 | 状态更新 |

**业务规则（写入 Agent 的 Skill，并由裁判程序强制执行）**
- 物料消耗：生产 1 单位产品 i 需 `bom[i][m]` 单位物料 m（配置文件）。
- 运费：`freight = base_fee + rate × qty × distance[supplier]`。
- 需求：`demand_i = market_size_i × price_elasticity(price_i) × ad_effect(ad_spend) / Σ 竞品吸引力`，带 ±10% 随机扰动（固定种子）。
- 违约：期末未交付订单计违约，累计 3 次破产。
- 结算：`net_asset = cash + inventory_value + receivables − payables`。

## 3. 核心流程（一轮）

```
裁判发布本轮市场信息 ──▶ 市场 Agent 决策 ──▶ 采购 Agent 决策 ──▶ 仓库 Agent 决策
   ──▶ 裁判校验(JSON Schema + 业务规则) ──▶ 结算并写库 ──▶ 发布下一轮
```

每个 Agent 可调用工具：`query(sql)`（只读白名单表）、`get_history(rounds)`、`get_rules(topic)`；禁止写库。

## 4. 功能需求（FR）与验收标准

**FR-1 环境与规则引擎**
- `rules.yaml` 定义产品、物料、BOM、供应商、运费、需求函数参数；裁判模块按规则结算。
- 验收：给定固定决策序列，净资产计算与手算一致（单测覆盖 3 轮）。

**FR-2 三个角色 Agent（LangGraph）**
- 每个角色一个节点，Prompt 模板来自 `skills/market.md` 等文件，必须注入对应业务规则片段；输出经 JSON Schema 校验，失败重试 2 次后用保守默认策略（如维持上轮价格）。
- 验收：非法输出不超过 5%；重试有日志。

**FR-3 SQL 工具**
- 只读连接 SQLite，白名单表 `market_state, inventory, orders, financials`；拒绝非 SELECT 语句；记录每次 SQL 与耗时。
- 验收：`UPDATE`/`DROP` 被拒绝并记录；每轮每个 Agent 至少 1 次查询。

**FR-4 基线对比**
- 基线 A：单个 Agent 一次输出全套决策；基线 B：固定策略（不改价、按上期销量采购）。
- 对比指标：单轮决策耗时、N 轮后净资产、违约次数、决策合法性比例。
- 验收：`scripts/run_match.py --rounds 6 --seed 42` 产出三种模式的对比表。

**FR-5 报告与可视化**
- 每轮价格、销量、库存、现金曲线；Agent 决策理由摘要（取 Prompt 要求的 `rationale` 字段）。
- 验收：Streamlit 页面可回放每轮状态。

## 5. 数据模型

```
games(game_id, seed, mode(multi|single|fixed), rounds, created_at)
rounds(game_id, round, market_json, settled_json)
decisions(id, game_id, round, role, body_json, rationale, latency_ms, tokens, valid)
sql_logs(id, decision_id, sql, rows, latency_ms, ok)
```

## 6. 技术栈

Python 3.11+，LangGraph，SQLite，Pydantic v2，Streamlit，pytest；LLM 封装同 P2（缓存、token 统计、FakeLLM）。

## 7. 评测指标（复刻完成后实测）

| 指标 | 说明 |
|---|---|
| 单轮决策耗时 | 从发布市场信息到三个角色全部返回合法决策 |
| 决策合法率 | 通过 Schema + 业务规则的决策占比 |
| 净资产 / 违约次数 | 多 Agent vs 单 Agent vs 固定策略，3 个种子取均值 |
| 工具使用率 | 每轮 SQL 查询次数与命中率 |
| 成本 | 平均 token/轮 |

## 8. 里程碑

| 阶段 | 内容 | 完成标准 |
|---|---|---|
| M0 | 规则引擎 + 结算单测 | 手算一致 |
| M1 | 三个 Agent + SQL 工具 + Schema 校验 | 6 轮跑通 |
| M2 | 基线模式 + 对比脚本 | 三种模式对比表 |
| M3 | Streamlit 回放 + 报告 | 演示可用 |
| M4 | README + 简历条目草稿 | 数字留空待填 |

## 9. 交付物

1. 可运行仓库；`rules.yaml`；3 个 Skill 文件。
2. `docs/match_report.md`：对比表、至少 1 个"Agent 决策违反业务规则被裁判拦截"的案例。
3. 简历条目草稿（数字留空待填）。

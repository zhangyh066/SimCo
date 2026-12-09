# SimCo

<div align="center">

**让每个经营决策，都有数据与账目可循。**

用市场、采购、仓库三个 Agent 和纯程序裁判，模拟定价、采购、生产、交付与财务结算的完整闭环。

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/LangGraph-工作流-4c78a8.svg)](https://github.com/langchain-ai/langgraph)
[![Streamlit](https://img.shields.io/badge/Streamlit-交互回放-007c83.svg)](https://streamlit.io/)
[![Tests](https://img.shields.io/badge/pytest-29_passed-2e8b57.svg)](#真实验收)

[产品能力](#产品能力) · [快速开始](#快速开始) · [技术架构](#技术架构) · [真实验收](#真实验收) · [实现决策](#实现决策) · [文档](#文档)

<img src="docs/screenshots/simco-console.png" alt="SimCo 多 Agent 经营模拟控制台" width="900">

</div>

## 为什么是 SimCo

传统经营沙盘需要手工计算需求、物料、运费、库存和现金流，一轮决策耗时且容易出错。SimCo 将这条链路拆成可验证的工程流程：

- **真实角色分工**：市场、采购、仓库分别使用专用 Prompt、业务规则和 SQL 快照，不把所有判断混在一次生成中。
- **裁判而非模型记账**：需求、BOM、采购运费、生产、交付、违约和净资产全部由确定性 Python 程序结算。
- **数据可复核**：每轮决策理由、原始 JSON、SQL 语句、重试、违规拦截和财务结果均写入 SQLite。
- **离线也能演示**：默认 FakeLLM 无需 API Key；真实模型走 OpenAI 兼容接口，固定 `temperature=0` 并缓存调用。
- **基线可比较**：内置单 Agent 和固定策略，对比决策耗时、净资产、违约、合法率、SQL 与 token。

SimCo 面向商赛训练、业务分析教学和 Agent 工程演示，使用模拟数据，**不连接真实企业，也不构成经营或投资建议**。

## 产品能力

| 模块 | 实现能力 |
|---|---|
| 多 Agent 工作流 | LangGraph 市场 → 采购 → 仓库顺序节点，真实模型与离线回放共用角色逻辑 |
| 经营规则引擎 | 固定种子需求扰动、BOM 扣料、次轮到货、供应商运费、应收应付与破产 |
| SQL 工具 | SELECT 单语句、表白名单、SQLite `query_only`、参数化查询与成功/拒绝日志 |
| 输出可靠性 | Pydantic v2 Schema、两次重试、保守降级、业务裁判二次校验 |
| 基线评测 | 多 Agent、单 Agent、固定策略三模式，支持单次或多种子均值报告 |
| 产品内对比 | 一键同种子三模式对比、净资产曲线、合法率/耗时/token 与对比报告下载 |
| 交互回放 | 对局创建、历史切换、经营流程带、财务账本、价格/销量/库存/现金曲线 |
| 经营诊断 | 缺货产品、裁判拦截、负现金与下一步动作，破产不止显示错误 |
| 导出分享 | 单局经营简报、逐轮 CSV、三模式 Markdown 报告与对比 CSV |
| 审计明细 | 每轮 rationale、订单交付、采购运费、SQL 耗时、重试和裁判拦截事件 |
| 工程质量 | 三轮手算、随机属性测试、新旧经营结果等价验证、桌面与移动端浏览器验收 |

## 快速开始

### 环境要求

- Windows 10/11。
- Python 3.11 或更高版本，安装时启用 **Add to PATH**。
- 默认无需 API Key、Docker、Node.js 或外部数据库。

### 一键启动（推荐）

克隆后双击根目录的 **`启动SimCo.bat`**：

```bash
git clone https://github.com/zhangyh066/SimCo.git
cd SimCo
启动SimCo.bat
```

启动器会自动：

1. 在项目 `.venv` 创建隔离环境。
2. 首次安装 `requirements.txt` 中的依赖。
3. 启动 `http://localhost:8501` 并打开浏览器。

以后双击即可直接运行。关闭命令窗口会停止本次服务。`.venv`、数据库和缓存不会进入 Git 仓库。

### 手动安装与启动

```bash
python -m pip install -r requirements.txt
streamlit run app.py
```

Linux/macOS 可执行相同 Python 命令；一键批处理目前仅面向 Windows。

### 运行三模式对比

```bash
python scripts/run_match.py --rounds 6 --seed 42
python scripts/run_match.py --rounds 6 --seeds 42 43 44
```

结果写入 `data/simco.db`，报告写入 `docs/match_report.md`。指定独立输出位置：

```bash
python scripts/run_match.py --rounds 6 --seed 42 \
  --db data/experiment.db --output docs/experiment_report.md
```

### 使用真实 LLM

默认使用 FakeLLM。配置以下环境变量后可切换真实 OpenAI 兼容接口：

| 变量 | 默认值 | 用途 |
|---|---|---|
| `OPENAI_BASE_URL` | `https://api.deepseek.com/v1` | OpenAI 兼容服务地址 |
| `OPENAI_API_KEY` | 无 | API 密钥，不随仓库分发 |
| `MODEL_NAME` | `deepseek-chat` | 模型名称 |
| `SIMCO_DB` | `data/simco.db` | 预留的数据库配置示例 |

```bash
export OPENAI_BASE_URL=https://api.deepseek.com/v1
export OPENAI_API_KEY=你的密钥
export MODEL_NAME=deepseek-chat
python scripts/run_match.py --rounds 6 --seed 42 --real-llm
```

Windows PowerShell 使用 `$env:OPENAI_API_KEY="..."`。也可在界面勾选“使用真实 LLM”。密钥只从环境变量读取，项目不会自动加载或上传 `.env`。

## 技术架构

```text
                   rules.yaml + 角色 Skill
                            |
                            v
裁判发布市场信息 --> 市场 Agent --> 采购 Agent --> 仓库 Agent
        |                 |              |              |
        |                 +------ 只读 SQL 工具 ---------+
        |                 |  财务 / 市场 / 库存 / 订单   |
        |                 +--------------+--------------+
        |                                |
        |                       Pydantic Schema + 重试/降级
        |                                |
        +------------ 纯程序裁判 <-------+
                         |
             需求 / BOM / 运费 / 交付 / 违约
                         |
                         v
             SQLite 状态、日志与 LLM 缓存
                         |
              +----------+-----------+
              |                      |
       Streamlit 逐轮回放      run_match.py 对比报告
```

| 层 | 技术 |
|---|---|
| Agent | LangGraph、角色 Skill、强制业务规则 Prompt |
| 模型 | OpenAI 兼容 Chat Completions、SQLite 缓存、FakeLLM |
| 校验 | Pydantic v2、业务规则复核、保守策略降级 |
| 数据 | SQLite、参数化 SELECT、白名单与只读模式 |
| 前端 | Streamlit、Pandas、响应式 CSS、键盘焦点与减少动态效果 |
| 测试 | pytest、Hypothesis、固定种子与手算基准 |

## 真实验收

以下是 **2026-12-08 本机验收快照**，不是线上服务承诺或真实模型经营成绩。

### 核心决策性能

同机六轮、种子 42；旧版 20 次、新版 100 次，取“发布市场信息到角色返回决策”的中位耗时，不包含真实网络 API。

| 模式 | 优化前 | 优化后 | 加速 |
|---|---:|---:|---:|
| 多 Agent | 90.63 ms | 0.39 ms | **232×** |
| 单 Agent | 44.57 ms | 0.21 ms | **209×** |
| 固定策略 | 51.80 ms | 0.32 ms | **162×** |

主要优化为整局事务、批量落库、YAML/Prompt/Schema 缓存、LangGraph 延迟编译和 FakeLLM 快速路径。整局还包含初始化、裁判与汇总，不能与核心决策加速混用。

### 三种子经营对比

每局计划六轮，使用 FakeLLM；多 Agent 与单 Agent 使用相同离线启发式，因此经营结果一致是预期行为。

| 模式 | 平均净资产 | 平均违约 | 合法率 | 破产局 |
|---|---:|---:|---:|---:|
| 多 Agent | 89,167.00 | 2 | 100% | 0 / 3 |
| 单 Agent | 89,167.00 | 2 | 100% | 0 / 3 |
| 固定策略 | 50,996.00 | 4 | 100% | 3 / 3 |

### 功能验证

- **29 项 pytest 测试通过**，其中 10 组 Hypothesis 属性测试。
- 新旧三模式逐轮业务字段和汇总结果完全一致。
- 真实执行 Windows 一键启动，独立环境安装成功，无邮箱或命令行交互。
- 桌面与 Pixel 7 移动视口均完成截图复核。
- 浏览器实际完成多 Agent 对局 `39f644043885`，流程、指标、图表与 SQL 回放正常。
- 2026-12-09 产品化复验：同种子三模式对比、模型来源、经营诊断、桌面布局和 Markdown 下载通过；下载文件已读取核对内容。

## 测试与发布质量

```bash
python -m pytest -q -p no:cacheprovider
python -m compileall -q simco scripts app.py
python scripts/run_match.py --rounds 6 --seeds 42 43 44
```

属性测试覆盖：降级合法性、历史窗口、缓存稳定性、供应商报价、数量上限、快速路径角色映射、LangGraph 状态传递、排产等价性、SQL 只读和报告模式子集。

## 项目结构

```text
assets/
  simco.css           # 控制台视觉、响应式、焦点与减少动态效果
config/
  rules.yaml          # 产品、BOM、供应商、需求与初始状态
skills/               # 市场、采购、仓库和单 Agent Prompt
simco/
  agents.py           # LangGraph、SQL 快照、重试与降级
  db.py               # SQLite Schema、事务和批量落库
  engine.py           # 纯程序裁判与财务结算
  llm.py              # OpenAI 兼容接口、缓存与 FakeLLM
  models.py           # Pydantic 决策模型
  simulation.py       # 对局编排、指标汇总与同种子三模式对比
  insights.py         # 经营诊断、逐轮导出与单局简报
  strategies.py       # 离线策略与固定基线
  tools.py            # 只读 SQL、历史与规则工具
  validation.py       # 业务规则校验
scripts/
  run_match.py        # 三模式评测与报告
tests/                # 手算、回归、SQL、安全与属性测试
docs/
  match_report.md     # 实测对比与裁判拦截案例
  screenshots/        # 真实界面验收截图
.streamlit/config.toml
启动SimCo.bat          # Windows 一键启动
app.py                # Streamlit 产品入口
```

## 实现决策

- **需求**：`market_size × (reference_price / price)^elasticity × ad_effect / competitor_attractiveness`，广告效应为 `1 + ad_sensitivity × ln(1 + ad_spend / ad_scale)`；固定种子生成 ±10% 扰动并取整。
- **采购**：同一物料每轮一个批次；运费为 `base_fee + rate × qty × distance`；当前供应商交期为一轮，本轮采购供下轮使用。
- **生产**：裁判先核算全部 BOM，原料不足则拒绝整个仓库决策，不隐式部分排产。
- **交付**：发货量是交付上限，实际交付取发货上限、需求和库存的最小值；不保留积压订单，每个产品未交足记一次违约，累计三次破产。
- **财务**：销售 20% 为下轮应收，采购货款 20% 为下轮应付；广告、运费和人工成本当轮支付。
- **净资产**：现金 + 标准成本库存 + 应收 − 应付。允许现金为负，破产只由违约触发。
- **可靠性**：首次调用后最多重试两次；仍非法则角色降级并记 invalid。业务违规由裁判拦截，原始内容保留。
- **SQL**：每轮每角色至少一次查询；真实 LLM 使用完整快照，FakeLLM 只保留财务查询，其余状态直接使用裁判上下文。
- **性能**：每局一个事务，日志与决策批量落库；本地模拟采用 `synchronous=OFF`，进程崩溃可能丢失最近对局。
- **缓存**：缓存键忽略随机对局 ID 和耗时，使同规则、同种子的跨对局真实调用可以命中。

## Roadmap

- **当前**：三角色经营闭环、双基线、SQLite 审计、Streamlit 回放、产品内对比、经营诊断、报告导出、属性测试与 Windows 一键启动。
- **后续可选**：在目标真实模型上进行多种子复测，补充更多供应商交期和人工接管策略。
- **明确不扩展**：多人联机、真实企业写入、公网部署、自动投资或真实经营建议。

## 数据与使用限制

- 所有经营数据均为模拟值，FakeLLM 的净资产、token 与耗时不代表真实模型能力。
- FakeLLM token 是字符估算；真实模型使用接口 `usage`。
- 真实 LLM 接口已实现，但当前没有配置密钥进行联网经营验收。
- 本地 SQLite 性能配置不适合生产账务；没有鉴权、多实例锁和公网安全方案。
- 一键启动依赖 Windows CMD、PowerShell 和可用的 Python；首次安装需要网络。

## 文档

- [三模式经营对比报告](docs/match_report.md)
- [原始产品需求与验收标准](P4_多Agent经营模拟.md)
- [规则配置](config/rules.yaml)
- [环境变量示例](.env.example)

## 简历条目草稿（数字待真实模型复测）

- 基于 LangGraph 搭建市场、采购、仓库三角色经营模拟工作流，设计只读 SQL 工具与强制业务规则 Prompt，将单轮方案生成耗时从 ___ 降至 ___，决策合法率达到 ___。
- 实现固定种子的需求、BOM、运费、交付和财务裁判引擎，通过 SQLite 留存决策与工具轨迹，完成 ___ 轮可回放模拟，净资产相对固定策略提升 ___，违约 ___ 次。
- 构建多 Agent、单 Agent 与固定策略三模式评测及 Streamlit 可视化，利用 Schema 校验、两次重试与保守降级将非法输出控制在 ___ 以内，平均成本 ___ token/轮。

> 仓库中的 FakeLLM 数字仅用于功能验证。真实简历指标应使用目标模型和至少三个种子复测后填写。

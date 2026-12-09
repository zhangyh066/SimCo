import json
from pathlib import Path
from statistics import mean
from typing import Any
MODE_NAMES = {"multi": "多 Agent", "single": "单 Agent 基线", "fixed": "固定策略基线"}
METRICS = ("decision_latency_ms", "net_asset", "defaults", "valid_rate", "tokens_per_round", "sql_queries_per_round", "sql_success_rate")

def aggregate(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    output = []
    for mode in MODE_NAMES:
        rows = [r["summary"] for r in results if r["mode"] == mode]
        if rows:
            output.append({"mode": mode, "runs": len(rows), **{key: mean(r[key] for r in rows) for key in METRICS},
                           "bankrupt_runs": sum(r["bankrupt"] for r in rows)})
    return output

def markdown_report(results: list[dict[str, Any]], rounds: int, seeds: list[int]) -> str:
    sources = "、".join(sorted({r["summary"].get("llm_mode", "fake") for r in results}))
    lines = ["# SimCo 三模式经营对比报告", "",
             f"> 配置：每局 {rounds} 轮；种子 `{', '.join(map(str, seeds))}`；temperature=0。",
             f"> 模型来源：{sources}。模拟经营数字不代表真实企业或模型能力。", "", "## 汇总对比（多种子均值）", "",
             "| 模式 | 运行数 | 决策耗时(ms) | 净资产 | 违约 | 合法率 | Token/轮 | SQL/轮 | SQL成功率 | 破产局 |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for row in aggregate(results):
        lines.append(f"| {MODE_NAMES[row['mode']]} | {row['runs']} | {row['decision_latency_ms']:.3f} | {row['net_asset']:.2f} | {row['defaults']:.2f} | {row['valid_rate']:.1%} | {row['tokens_per_round']:.1f} | {row['sql_queries_per_round']:.1f} | {row['sql_success_rate']:.1%} | {row['bankrupt_runs']} |")
    lines += ["", "## 每局明细", "", "| 模式 | 种子 | Game ID | 轮数 | 净资产 | 违约 | 合法率 |", "|---|---:|---|---:|---:|---:|---:|"]
    for result in results:
        row = result["summary"]
        lines.append(f"| {MODE_NAMES[row['mode']]} | {row['seed']} | `{row['game_id']}` | {row['rounds_completed']} | {row['net_asset']:.2f} | {row['defaults']} | {row['valid_rate']:.1%} |")
    case = next(({"game_id": r["game_id"], "round": row["round"], **v} for r in results for row in r.get("round_rows", [])
                 for v in json.loads(row["settled_json"])["violations"]), None)
    lines += ["", "## 裁判拦截案例", ""]
    if case:
        lines += [f"对局 `{case['game_id']}` 第 {case['round']} 轮，角色 `{case['role']}` 被拦截。", "",
                  "```json", json.dumps(case["rejected"], ensure_ascii=False, indent=2), "```",
                  f"原因：{'；'.join(case['errors'])}。该角色回退保守策略，决策记 invalid。", ""]
    else:
        lines += ["构造案例：仓库生产 P1=500、P2=500，需要 M1=1500、M2=1500；库存不足时裁判按 BOM 拒绝整个仓库决策并回退。",
                  "属性测试与 `test_judge_rejects_material_shortage` 覆盖此路径。", ""]
    lines += ["## 指标口径", "", "- 决策耗时：发布市场信息到角色返回决策，不含裁判结算。",
              "- 合法率：最终 Schema 合法且未被裁判拦截；重试成功计合法。",
              "- 净资产：现金 + 标准成本库存 + 应收 − 应付；SQL 成功率含被拒语句。", ""]
    return "\n".join(lines)

def write_report(path: str | Path, results: list[dict], rounds: int, seeds: list[int]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(markdown_report(results, rounds, seeds), encoding="utf-8")

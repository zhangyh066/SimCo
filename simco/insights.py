from typing import Any
from .report import MODE_NAMES


def diagnose(rounds: list[dict[str, Any]]) -> dict[str, Any]:
    if not rounds:
        return {"title": "还没有经营结果", "summary": "运行一局后，这里会解释履约、现金和下一步动作。", "actions": ["选择模式并运行新对局。"]}
    latest = rounds[-1]
    unmet = {p: latest["demand"][p] - latest["sales"].get(p, 0) for p in latest["demand"] if latest["demand"][p] > latest["sales"].get(p, 0)}
    violations = latest.get("violations", [])
    if latest["bankrupt"]:
        title = "破产原因：累计违约达到上限"
    elif unmet:
        title = f"本轮有 {sum(unmet.values())} 件需求未交付"
    else:
        title = "本轮订单全部交付"
    if violations:
        summary = "裁判拦截了非法决策：" + "；".join(error for v in violations for error in v["errors"])
    elif unmet:
        summary = "、".join(f"{p} 缺 {qty} 件" for p, qty in unmet.items()) + "。缺口来自需求、库存或生产排程的共同约束。"
    else:
        summary = f"本轮收入 ¥{latest['revenue']:,.2f}，期末现金 ¥{latest['cash']:,.2f}，没有新增履约违约。"
    actions = []
    if violations:
        actions.append("先查看“重试与拦截”，修正被拦截角色的数量、定价或原料约束。")
    if unmet:
        actions.append("优先检查缺货产品的期初库存和排产；下一局为这些产品保留安全库存，而不是只增加广告。")
    if latest["cash"] < 0:
        actions.append("现金为负：减少当轮采购与广告，优先回款，避免只追求收入增长。")
    if not actions:
        actions.append("进入“模式对比”，用相同种子检查净资产提升是否来自真实策略差异，而非随机需求。")
    return {"title": title, "summary": summary, "actions": actions}


def round_rows(rounds: list[dict[str, Any]], game_id: str, mode: str, seed: int) -> list[dict[str, Any]]:
    return [{"game_id": game_id, "mode": mode, "seed": seed, "round": row["round"],
             "net_asset": row["net_asset"], "cash": row["cash"], "revenue": row["revenue"],
             "demand": sum(row["demand"].values()), "sales": sum(row["sales"].values()),
             "defaults": row["defaults_this_round"], "decision_latency_ms": row["decision_latency_ms"]} for row in rounds]


def game_markdown(summary: dict[str, Any], rounds: list[dict[str, Any]], decisions: list[dict[str, Any]]) -> str:
    diagnosis = diagnose(rounds)
    lines = [f"# SimCo 经营简报 · {summary['game_id']}", "",
             f"- 模式：{MODE_NAMES[summary['mode']]}；种子：{summary['seed']}；模型来源：{summary['llm_mode']}",
             f"- 完成轮数：{summary['rounds_completed']}；期末净资产：¥{summary['net_asset']:,.2f}",
             f"- 累计违约：{summary['defaults']}；决策合法率：{summary['valid_rate']:.1%}", "",
             f"## {diagnosis['title']}", "", diagnosis["summary"], ""]
    lines += [f"- {action}" for action in diagnosis["actions"]]
    lines += ["", "## 逐轮结果", "", "| 轮次 | 需求 | 交付 | 收入 | 现金 | 净资产 | 本轮违约 |", "|---:|---:|---:|---:|---:|---:|---:|"]
    for row in rounds:
        lines.append(f"| {row['round']} | {sum(row['demand'].values())} | {sum(row['sales'].values())} | {row['revenue']:.2f} | {row['cash']:.2f} | {row['net_asset']:.2f} | {row['defaults_this_round']} |")
    lines += ["", "## 决策理由", ""]
    for row in decisions:
        lines.append(f"### 第 {row['round']} 轮 · {row['role']}\n\n{row['rationale']}\n")
    return "\n".join(lines)

from typing import Any

def targets(rules: dict) -> dict[str, int]:
    return {p: min(rules["game"]["max_order_qty"], 85 if p == "P1" else 60) for p in rules["products"]}

def allocate(products: dict, inventory: dict, targets: dict) -> dict[str, int]:
    remaining = {m: inventory.get(m, 0) for m in {m for p in products.values() for m in p["bom"]}}
    quantities = dict.fromkeys(products, 0)
    while True:
        active = [p for p, data in products.items() if quantities[p] < targets[p] and all(remaining[m] >= amount for m, amount in data["bom"].items())]
        if not active: return quantities
        steps = min(min(targets[p] - quantities[p] for p in active), min(remaining[m] // sum(products[p]["bom"].get(m, 0) for p in active) for m in remaining))
        if steps == 0: active, steps = active[:1], 1
        for p in active:
            quantities[p] += steps
        for m in remaining:
            remaining[m] -= steps * sum(products[p]["bom"].get(m, 0) for p in active)

def heuristic_decision(role: str, state: dict[str, Any]) -> dict[str, Any]:
    rules, products, inventory = state["rules"], state["rules"]["products"], state["inventory"]
    if role == "market":
        return {"pricing": [{"product_id": p, "price": float(data["reference_price"])} for p, data in products.items()],
                "ad_spend": 0, "rationale": "参考价兼顾需求与毛利；供应尚未验证前不投广告，控制履约风险。"}
    if role == "purchase":
        purchase = []
        for material in rules["materials"]:
            required = sum(products[p]["bom"].get(material, 0) * qty for p, qty in targets(rules).items())
            qty = max(0, required - inventory.get(material, 0))
            supplier = min(rules["suppliers"], key=lambda s: rules["suppliers"][s]["prices"][material])
            if qty: purchase.append({"material_id": material, "supplier_id": supplier, "qty": qty})
        return {"purchase": purchase, "rationale": "按目标产量和 BOM 扣除现有原料，选择单价较低的供应商。"}
    if role == "warehouse":
        production = allocate(products, inventory, targets(rules))
        return {"production": [{"product_id": p, "qty": qty} for p, qty in production.items()],
                "shipments": [{"product_id": p, "qty": min(200, rules["game"]["max_order_qty"])} for p in products],
                "rationale": "按目标量和现有原料压缩排产，以充足发货上限优先满足订单。"}
    if role == "single":
        return {**heuristic_decision("market", state), **heuristic_decision("purchase", state),
                **heuristic_decision("warehouse", state), "rationale": "统一定价、按 BOM 补料并安排生产，优先满足本轮需求。"}
    raise ValueError(role)

def fixed_decisions(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rules, products, inventory = state["rules"], state["rules"]["products"], state["inventory"]
    prices, sales, limit = state.get("current_prices", {}), state.get("previous_sales", {}), rules["game"]["max_order_qty"]
    production = {p: min(limit, int(sales.get(p, 20 if p == "P1" else 12))) for p in products}
    purchase = []
    for material in rules["materials"]:
        qty = max(0, sum(products[p]["bom"].get(material, 0) * qty for p, qty in production.items()) - inventory.get(material, 0))
        if qty:
            supplier = min(rules["suppliers"], key=lambda s: rules["suppliers"][s]["prices"][material]); purchase.append({"material_id": material, "supplier_id": supplier, "qty": qty})
    return {
        "market": {"pricing": [{"product_id": p, "price": float(prices.get(p, data["reference_price"]))} for p, data in products.items()], "ad_spend": 0, "rationale": "固定策略：不改变价格且不投广告。"},
        "purchase": {"purchase": purchase, "rationale": "固定策略：按上期销量对应的 BOM 缺口采购。"},
        "warehouse": {"production": [{"product_id": p, "qty": qty} for p, qty in production.items()],
                      "shipments": [{"product_id": p, "qty": min(200, limit)} for p in products],
                      "rationale": "固定策略：按上期销量生产，尽可能交付。"},
    }

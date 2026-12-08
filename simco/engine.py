import math, random
from typing import Any
from .db import Database
from .models import DecisionModel, MarketDecision, PurchaseDecision, WarehouseDecision
from .validation import business_violations

class Judge:
    def __init__(self, db: Database, rules: dict[str, Any], seed: int):
        self.db, self.rules, self.rng = db, rules, random.Random(seed)
        self.prices = {p: data["reference_price"] for p, data in rules["products"].items()}
        self.defaults = 0
        self.values = {item: db.unit_value(item, rules) for key in ("products", "materials") for item in rules[key]}
    def publish_market(self, game_id: str, round_no: int) -> dict[str, Any]:
        products = self.rules["products"]
        self.db.conn.executemany("INSERT INTO market_state VALUES (?,?,?,?,?,0)", [(game_id, round_no, p, d["market_size"], d["reference_price"]) for p, d in products.items()])
        return {"round": round_no, "products": {p: {"market_size": d["market_size"], "competitor_price": d["reference_price"]} for p, d in products.items()}}
    def _fallback(self, role: str) -> DecisionModel:
        if role == "market": return MarketDecision(pricing=[{"product_id": p, "price": price} for p, price in self.prices.items()], ad_spend=0, rationale="裁判降级：维持上轮价格，不投广告。")
        if role == "purchase": return PurchaseDecision(purchase=[], rationale="裁判降级：非法采购被拦截，本轮不采购。")
        return WarehouseDecision(production=[], shipments=[], rationale="裁判降级：非法仓库决策被拦截，本轮不生产、不发货。")
    def settle(self, game_id: str, round_no: int, decisions: dict[str, DecisionModel], decision_ids: dict[str, int], market: dict, decision_latency_ms: float = 0) -> dict[str, Any]:
        violations = []
        for role in ("market", "purchase", "warehouse"):
            errors = business_violations(role, decisions[role].model_dump(), self.rules)
            if errors:
                violations.append({"role": role, "errors": errors, "rejected": decisions[role].model_dump()})
                self.db.invalidate_decision(decision_ids[role])
                self.db.log_event(decision_ids[role], round_no, "judge_reject", "；".join(errors))
                decisions[role] = self._fallback(role)
        inventory, previous = self.db.latest_inventory(game_id), self.db.latest_financials(game_id)
        cash = previous["cash"] + previous["receivables"] - previous["payables"]
        market_decision, purchase_decision, warehouse_decision = decisions["market"], decisions["purchase"], decisions["warehouse"]
        prices = {item.product_id: item.price for item in market_decision.pricing}
        cash, demand_rules = cash - market_decision.ad_spend, self.rules["demand"]
        ad_effect = 1 + demand_rules["ad_sensitivity"] * math.log1p(market_decision.ad_spend / demand_rules["ad_scale"])
        demand, noise = {}, {}
        for product_id, product in self.rules["products"].items():
            noise[product_id] = self.rng.uniform(1 - demand_rules["random_noise"], 1 + demand_rules["random_noise"])
            demand[product_id] = max(0, round(product["market_size"] * (product["reference_price"] / prices[product_id]) ** product["elasticity"] * ad_effect / demand_rules["competitor_attractiveness"] * noise[product_id]))
        production = {item.product_id: item.qty for item in warehouse_decision.production}
        requirements = {m: sum(self.rules["products"][p]["bom"].get(m, 0) * qty for p, qty in production.items()) for m in self.rules["materials"]}
        shortages = {m: qty - inventory.get(m, 0) for m, qty in requirements.items() if qty > inventory.get(m, 0)}
        if shortages:
            errors = [f"{m} 原料缺口 {shortage}" for m, shortage in shortages.items()]
            violations.append({"role": "warehouse", "errors": errors, "rejected": warehouse_decision.model_dump()})
            self.db.invalidate_decision(decision_ids["warehouse"])
            self.db.log_event(decision_ids["warehouse"], round_no, "judge_reject", "；".join(errors))
            warehouse_decision, production = self._fallback("warehouse"), {}
        production_cost = sum(self.rules["products"][p]["labor_cost"] * qty for p, qty in production.items())
        for product_id, qty in production.items():
            for material_id, amount in self.rules["products"][product_id]["bom"].items():
                inventory[material_id] = inventory.get(material_id, 0) - amount * qty
            inventory[product_id] = inventory.get(product_id, 0) + qty
        cash -= production_cost
        purchase_cost = freight_total = new_payables = 0.0
        purchase_lines, credit_ratio = [], self.rules["game"]["supplier_credit_ratio"]
        for item in purchase_decision.purchase:
            supplier = self.rules["suppliers"][item.supplier_id]
            material_cost = supplier["prices"][item.material_id] * item.qty
            freight = supplier["base_fee"] + supplier["rate"] * item.qty * supplier["distance"]
            purchase_cost, freight_total = purchase_cost + material_cost, freight_total + freight
            new_payables += material_cost * credit_ratio
            cash -= material_cost * (1 - credit_ratio) + freight
            inventory[item.material_id] = inventory.get(item.material_id, 0) + item.qty
            purchase_lines.append({**item.model_dump(), "material_cost": material_cost, "freight": freight, "arrival_round": round_no + supplier["lead_time"]})
        shipments = {item.product_id: item.qty for item in warehouse_decision.shipments}
        sales, order_lines, defaults_this_round, revenue = {}, [], 0, 0.0
        for product_id in self.rules["products"]:
            delivered = min(demand[product_id], shipments.get(product_id, 0), inventory.get(product_id, 0))
            inventory[product_id] = inventory.get(product_id, 0) - delivered
            revenue += delivered * prices[product_id]
            sales[product_id] = delivered
            defaulted = int(delivered < demand[product_id])
            defaults_this_round += defaulted
            order_lines.append({"product_id": product_id, "qty": demand[product_id], "delivered": delivered, "unit_price": prices[product_id], "defaulted": defaulted})
        self.db.conn.executemany("INSERT INTO orders(game_id,round,product_id,qty,delivered,unit_price,defaulted) VALUES (?,?,?,?,?,?,?)", [(game_id, round_no, p, demand[p], sales[p], prices[p], int(sales[p] < demand[p])) for p in self.rules["products"]])
        self.db.conn.executemany("UPDATE market_state SET demand=? WHERE game_id=? AND round=? AND product_id=?", [(demand[p], game_id, round_no, p) for p in self.rules["products"]])
        receivables = revenue * self.rules["game"]["credit_sales_ratio"]
        cash += revenue - receivables
        self.db.conn.executemany("INSERT INTO inventory VALUES (?,?,?,?,?,?)", [(game_id, round_no, item, "product" if item in self.rules["products"] else "material", qty, self.values[item]) for item, qty in inventory.items()])
        inventory_value = sum(inventory[item] * self.values[item] for item in inventory)
        net_asset = cash + inventory_value + receivables - new_payables
        self.defaults += defaults_this_round
        bankrupt = self.defaults >= self.rules["game"]["bankruptcy_defaults"]
        self.db.conn.execute("INSERT INTO financials VALUES (?,?,?,?,?,?,?,?)", (game_id, round_no, cash, receivables, new_payables, inventory_value, net_asset, int(bankrupt)))
        settled = {
            "round": round_no, "prices": prices, "ad_spend": market_decision.ad_spend, "demand": demand,
            "demand_noise": noise, "sales": sales, "orders": order_lines, "production": production,
            "production_cost": production_cost, "purchases": purchase_lines, "purchase_cost": purchase_cost,
            "freight": freight_total, "revenue": revenue, "cash": cash, "receivables": receivables,
            "payables": new_payables, "collected_receivables": previous["receivables"], "paid_payables": previous["payables"],
            "inventory": inventory, "inventory_value": inventory_value, "net_asset": net_asset,
            "defaults_this_round": defaults_this_round, "cumulative_defaults": self.defaults, "bankrupt": bankrupt,
            "violations": violations, "decision_latency_ms": decision_latency_ms,
        }
        self.prices = prices
        market.update(prices=prices, ad_spend=market_decision.ad_spend, demand=demand)
        self.db.save_round(game_id, round_no, market, settled)
        return settled

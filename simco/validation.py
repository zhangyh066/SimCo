from typing import Any

def business_violations(role: str, body: dict[str, Any], rules: dict[str, Any]) -> list[str]:
    errors, products, limit = [], rules["products"], rules["game"]["max_order_qty"]
    if role == "market":
        ids = [p["product_id"] for p in body["pricing"]]
        if set(ids) != set(products) or len(ids) != len(products): errors.append("每个产品必须恰好定价一次")
        errors += [f"{p['product_id']} 定价超出允许区间" for p in body["pricing"] if p["product_id"] in products and not products[p["product_id"]]["min_price"] <= p["price"] <= products[p["product_id"]]["max_price"]]
        if body["ad_spend"] > rules["game"]["max_ad_spend"]: errors.append("广告费超过本轮上限")
    elif role == "purchase":
        for item in body["purchase"]:
            material, supplier = item["material_id"], item["supplier_id"]
            if material not in rules["materials"] or supplier not in rules["suppliers"] or material not in rules["suppliers"][supplier]["prices"]: errors.append("采购物料、供应商或供应商报价不存在")
            if item["qty"] > limit: errors.append(f"{material} 采购量超过单批上限")
        if len({p["material_id"] for p in body["purchase"]}) != len(body["purchase"]): errors.append("同一物料重复采购，应合并为一个批次")
    elif role == "warehouse":
        for field in ("production", "shipments"):
            ids = [p["product_id"] for p in body[field]]
            if len(ids) != len(set(ids)): errors.append(f"{field} 中产品重复")
            errors += [f"未知产品或数量超限：{p['product_id']}" for p in body[field] if p["product_id"] not in products or p["qty"] > limit]
    return errors

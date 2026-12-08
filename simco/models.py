import json
from pydantic import BaseModel, ConfigDict, Field
class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")
class Decision(Strict):
    rationale: str = Field(min_length=1, max_length=1000)
class Pricing(Strict):
    product_id: str
    price: float = Field(gt=0, allow_inf_nan=False)
class MarketDecision(Decision):
    pricing: list[Pricing]
    ad_spend: float = Field(ge=0, allow_inf_nan=False)
class Purchase(Strict):
    material_id: str
    supplier_id: str
    qty: int = Field(ge=0)
class PurchaseDecision(Decision):
    purchase: list[Purchase]
class Shipment(Strict):
    product_id: str
    qty: int = Field(ge=0)
class WarehouseDecision(Decision):
    production: list[Shipment]
    shipments: list[Shipment]
class SingleDecision(MarketDecision):
    purchase: list[Purchase]
    production: list[Shipment]
    shipments: list[Shipment]

DecisionModel = MarketDecision | PurchaseDecision | WarehouseDecision
SCHEMAS = {"market": MarketDecision, "purchase": PurchaseDecision, "warehouse": WarehouseDecision, "single": SingleDecision}
SCHEMA_JSON = {role: json.dumps(model.model_json_schema(), ensure_ascii=False) for role, model in SCHEMAS.items()}
def empty_decision(role: str, context: dict) -> DecisionModel | SingleDecision:
    prices = context.get("current_prices", {})
    market = MarketDecision(pricing=[{"product_id": p, "price": prices.get(p, d["reference_price"])} for p, d in context["rules"]["products"].items()], ad_spend=0, rationale="保守策略：维持原价，不投广告。")
    if role == "market": return market
    if role == "single": return SingleDecision(**market.model_dump(), purchase=[], production=[], shipments=[])
    if role == "purchase": return PurchaseDecision(purchase=[], rationale="保守策略：本轮不采购。")
    return WarehouseDecision(production=[], shipments=[], rationale="保守策略：本轮不生产、不发货。")

def split_single(body: SingleDecision) -> dict[str, DecisionModel]:
    return {"market": MarketDecision.model_construct(pricing=body.pricing, ad_spend=body.ad_spend, rationale=body.rationale),
            "purchase": PurchaseDecision.model_construct(purchase=body.purchase, rationale=body.rationale),
            "warehouse": WarehouseDecision.model_construct(production=body.production, shipments=body.shipments, rationale=body.rationale)}

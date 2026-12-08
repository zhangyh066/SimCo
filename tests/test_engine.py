import random

import pytest

from simco.engine import Judge
from simco.models import MarketDecision, PurchaseDecision, WarehouseDecision


def decisions():
    return {
        "market": MarketDecision(
            pricing=[{"product_id": "P1", "price": 120}, {"product_id": "P2", "price": 180}],
            ad_spend=0,
            rationale="手算测试",
        ),
        "purchase": PurchaseDecision(
            purchase=[{"material_id": "M1", "supplier_id": "S1", "qty": 10}], rationale="手算测试"
        ),
        "warehouse": WarehouseDecision(
            production=[{"product_id": "P1", "qty": 2}], shipments=[], rationale="手算测试"
        ),
    }


def test_three_round_net_asset_matches_manual_calculation(db, rules):
    for product in rules["products"].values():
        product["market_size"] = 0
    game_id = db.create_game(7, "fixed", 3, rules)
    judge = Judge(db, rules, 7)
    expected_cash = [19748, 19460, 19172]
    expected_inventory = [17064, 17268, 17472]
    expected_assets = [36776, 36692, 36608]
    for round_no in range(1, 4):
        market = judge.publish_market(game_id, round_no)
        settled = judge.settle(game_id, round_no, decisions(), {}, market)
        assert settled["freight"] == 84
        assert settled["production_cost"] == 24
        assert settled["payables"] == 36
        assert settled["cash"] == pytest.approx(expected_cash[round_no - 1])
        assert settled["inventory_value"] == pytest.approx(expected_inventory[round_no - 1])
        assert settled["net_asset"] == pytest.approx(expected_assets[round_no - 1])


def test_demand_delivery_and_receivables_match_manual_calculation(db, rules):
    game_id = db.create_game(9, "fixed", 1, rules)
    judge = Judge(db, rules, 9)
    market = judge.publish_market(game_id, 1)
    body = decisions()
    body["purchase"].purchase = []
    body["warehouse"].production = []
    body["warehouse"] = WarehouseDecision(
        production=[], shipments=[{"product_id": "P1", "qty": 200}, {"product_id": "P2", "qty": 200}],
        rationale="手算测试",
    )
    settled = judge.settle(game_id, 1, body, {}, market)
    rng = random.Random(9)
    p1_demand = round(60 * rng.uniform(0.9, 1.1))
    p2_demand = round(42 * rng.uniform(0.9, 1.1))
    assert settled["demand"] == {"P1": p1_demand, "P2": p2_demand}
    assert settled["sales"] == {"P1": min(30, p1_demand), "P2": min(20, p2_demand)}
    assert settled["cash"] == pytest.approx(20000 + 0.8 * settled["revenue"])
    assert settled["receivables"] == pytest.approx(0.2 * settled["revenue"])
    cost_of_goods_sold = settled["sales"]["P1"] * 58 + settled["sales"]["P2"] * 56
    assert settled["net_asset"] == pytest.approx(36860 + settled["revenue"] - cost_of_goods_sold)


def test_judge_rejects_material_shortage(db, rules):
    game_id = db.create_game(1, "multi", 1, rules)
    judge = Judge(db, rules, 1)
    market = judge.publish_market(game_id, 1)
    body = decisions()
    body["warehouse"] = WarehouseDecision(
        production=[{"product_id": "P1", "qty": 500}, {"product_id": "P2", "qty": 500}],
        shipments=[], rationale="非法排产",
    )
    decision_id = db.begin_decision(game_id, 1, "warehouse")
    db.finish_decision(decision_id, body["warehouse"].model_dump(), "非法排产", 0, 0, True)
    settled = judge.settle(game_id, 1, body, {"market": 0, "purchase": 0, "warehouse": decision_id}, market)
    assert settled["production"] == {}
    assert settled["violations"][0]["role"] == "warehouse"
    assert "原料缺口" in settled["violations"][0]["errors"][0]
    assert db.conn.execute("SELECT valid FROM decisions WHERE id=?", (decision_id,)).fetchone()[0] == 0

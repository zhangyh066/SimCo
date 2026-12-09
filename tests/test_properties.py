import json
import sqlite3
from copy import deepcopy

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from simco.llm import FakeLLM, cache_key
from simco.models import empty_decision, split_single
from simco.report import aggregate, markdown_report
from simco.simulation import run_game
from simco.strategies import allocate, heuristic_decision
from simco.tools import ReadOnlySQLTools
from simco.validation import business_violations

settings.register_profile("review", max_examples=20, derandomize=True,
                          suppress_health_check=[HealthCheck.function_scoped_fixture])
settings.load_profile("review")


@given(mode=st.sampled_from(["multi", "single", "fixed"]), seed=st.integers(0, 1000),
       limit=st.integers(1, 500))
def test_property_run_game_role_mapping_and_quantity_limits(db, rules, mode, seed, limit):
    rules["game"]["max_order_qty"] = limit
    result = run_game(1, seed, mode, db=db, rules=rules)
    game_id = result["game_id"]
    rows = db.decision_rows(game_id)
    assert {row["role"] for row in rows} == ({"market", "purchase", "warehouse"} if mode != "single" else {"single"})
    assert all(row["valid"] for row in rows)
    settled = json.loads(db.round_rows(game_id)[0]["settled_json"])
    assert not settled["violations"]
    assert all(qty <= limit for qty in settled["production"].values())


@given(mode=st.sampled_from(["multi", "single"]), seed=st.integers(0, 1000))
def test_property_langgraph_preserves_state_between_nodes(db, rules, mode, seed):
    role = "single" if mode == "single" else "market"
    state = {"rules": rules, "inventory": db.latest_inventory(db.create_game(seed, mode, 1, rules))}
    response = json.dumps(heuristic_decision(role, state), ensure_ascii=False)
    result = run_game(1, seed, mode, db=db, rules=rules, llm=FakeLLM({role: [response]}))
    assert result["summary"]["rounds_completed"] == 1
    assert result["summary"]["valid_rate"] == 1


@given(p1=st.floats(60, 240, allow_nan=False), p2=st.floats(90, 360, allow_nan=False),
       role=st.sampled_from(["market", "purchase", "warehouse", "single"]))
def test_property_fallback_is_always_business_valid(rules, p1, p2, role):
    context = {"rules": rules, "current_prices": {"P1": p1, "P2": p2}}
    body = empty_decision(role, context)
    bodies = split_single(body) if role == "single" else {role: body}
    for name, decision in bodies.items():
        assert business_violations(name, decision.model_dump(), rules) == []


@given(values=st.lists(st.integers(), max_size=8), rounds=st.integers(-20, 20))
def test_property_history_window_matches_nonpositive_contract(db, values, rounds):
    tools = ReadOnlySQLTools(db)
    tools.history = values
    assert tools.get_history(rounds) == (values[-rounds:] if rounds > 0 else [])


@given(first=st.uuids(), second=st.uuids(), latency=st.floats(0, 10000, allow_nan=False))
def test_property_cache_ignores_volatile_ids_and_latency(first, second, latency):
    context = {"game_id": str(first), "round": 2, "history": [{"decision_latency_ms": latency}],
               "sql_snapshot": {"financials": [{"game_id": str(first), "cash": 100}]}}
    changed = deepcopy(context)
    changed["game_id"] = str(second)
    changed["sql_snapshot"]["financials"][0]["game_id"] = str(second)
    changed["history"][0]["decision_latency_ms"] = latency + 1
    assert cache_key("m", "market", "p", context) == cache_key("m", "market", "p", changed)
    changed["round"] = 3
    assert cache_key("m", "market", "p", context) != cache_key("m", "market", "p", changed)


@given(material=st.sampled_from(["M1", "M2"]), supplier=st.sampled_from(["S1", "S2"]))
def test_property_missing_supplier_quote_is_rejected(rules, material, supplier):
    rules = deepcopy(rules)
    del rules["suppliers"][supplier]["prices"][material]
    body = {"purchase": [{"material_id": material, "supplier_id": supplier, "qty": 1}]}
    assert business_violations("purchase", body, rules)


@given(inventory=st.fixed_dictionaries({"M1": st.integers(0, 35), "M2": st.integers(0, 35)}),
       targets=st.fixed_dictionaries({"P1": st.integers(0, 15), "P2": st.integers(0, 15)}))
def test_property_batch_allocation_equals_naive(rules, inventory, targets):
    products = rules["products"]
    remaining = inventory.copy()
    expected = dict.fromkeys(products, 0)
    progressed = True
    while progressed:
        progressed = False
        for product_id, product in products.items():
            if expected[product_id] < targets[product_id] and all(remaining[m] >= n for m, n in product["bom"].items()):
                expected[product_id] += 1
                for material, amount in product["bom"].items():
                    remaining[material] -= amount
                progressed = True
    assert allocate(products, inventory, targets) == expected


@given(sql=st.sampled_from(["UPDATE financials SET cash=0", "DROP TABLE orders",
                            "DELETE FROM inventory", "SELECT * FROM games",
                            "SELECT * FROM financials; DROP TABLE financials"]))
def test_property_readonly_never_changes_state(db, rules, sql):
    game_id = db.create_game(1, "fixed", 1, rules)
    before = db.latest_financials(game_id)["cash"]
    with pytest.raises((ValueError, sqlite3.Error)):
        ReadOnlySQLTools(db).query(sql)
    assert db.latest_financials(game_id)["cash"] == before
    assert db.conn.execute("SELECT ok FROM sql_logs ORDER BY id DESC LIMIT 1").fetchone()[0] == 0


@given(modes=st.lists(st.sampled_from(["multi", "single", "fixed"]), min_size=1, max_size=6))
def test_property_aggregate_supports_any_mode_subset(modes):
    results = [{"mode": mode, "summary": {"decision_latency_ms": 1, "net_asset": 2, "defaults": 0,
               "valid_rate": 1, "tokens_per_round": 3, "sql_queries_per_round": 1,
               "sql_success_rate": 1, "bankrupt": False}} for mode in modes]
    assert {row["mode"] for row in aggregate(results)} == set(modes)


@given(sources=st.lists(st.sampled_from(["fake", "openai", "fixed"]), min_size=1, max_size=5, unique=True))
def test_property_report_declares_persisted_model_sources(sources):
    results = []
    for index, source in enumerate(sources):
        results.append({"mode": list(["multi", "single", "fixed"])[index % 3], "summary": {
            "game_id": str(index), "mode": list(["multi", "single", "fixed"])[index % 3], "seed": 42, "llm_mode": source, "rounds_completed": 1,
            "decision_latency_ms": 1, "net_asset": 2, "defaults": 0, "valid_rate": 1,
            "tokens_per_round": 3, "sql_queries_per_round": 1, "sql_success_rate": 1, "bankrupt": False}})
    report = markdown_report(results, 1, [42])
    for source in sources:
        assert source in report

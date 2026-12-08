import pytest

from simco.report import aggregate
from simco.simulation import run_game


@pytest.mark.parametrize("mode", ["multi", "single"])
def test_six_round_game_is_reproducible(db, rules, mode):
    first = run_game(rounds=6, seed=42, mode=mode, db=db, rules=rules)
    second = run_game(rounds=6, seed=42, mode=mode, db=db, rules=rules)
    assert first["summary"]["rounds_completed"] == 6
    assert first["summary"]["net_asset"] == pytest.approx(second["summary"]["net_asset"])
    assert first["summary"]["defaults"] == second["summary"]["defaults"]


def test_fixed_strategy_uses_no_tokens(db, rules):
    result = run_game(rounds=2, seed=42, mode="fixed", db=db, rules=rules)
    assert result["summary"]["tokens_per_round"] == 0


def test_aggregate_contains_all_modes():
    results = [
        {"mode": mode, "summary": {
            "decision_latency_ms": 1, "net_asset": 2, "defaults": 3, "valid_rate": 1,
            "tokens_per_round": 4, "sql_queries_per_round": 5, "sql_success_rate": 1, "bankrupt": False,
        }} for mode in ("multi", "single", "fixed")
    ]
    assert [row["mode"] for row in aggregate(results)] == ["multi", "single", "fixed"]

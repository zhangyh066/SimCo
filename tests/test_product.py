import json
import sqlite3

from simco.db import Database
from simco.insights import diagnose, game_markdown, round_rows
from simco.simulation import run_comparison, run_game


def test_comparison_runs_all_modes_with_same_seed_and_export_rows(db, rules):
    results = run_comparison(1, 77, db)
    assert [r["mode"] for r in results] == ["multi", "single", "fixed"]
    assert {r["seed"] for r in results} == {77}
    assert all(r["round_rows"] for r in results)
    assert all(r["summary"]["llm_mode"] == expected for r, expected in zip(results, ["fake", "fake", "fixed"]))


def test_diagnose_identifies_shortage_and_negative_cash():
    row = {"round": 1, "demand": {"P1": 10, "P2": 5}, "sales": {"P1": 7, "P2": 5},
           "revenue": 100, "cash": -20, "bankrupt": False, "violations": [], "defaults_this_round": 1}
    result = diagnose([row])
    assert "3 件" in result["title"]
    assert "P1 缺 3 件" in result["summary"]
    assert len(result["actions"]) == 2
    assert "现金为负" in result["actions"][1]


def test_diagnose_empty_and_fulfilled_states():
    assert "还没有" in diagnose([])["title"]
    row = {"round": 1, "demand": {"P1": 3}, "sales": {"P1": 3}, "revenue": 360,
           "cash": 1000, "bankrupt": False, "violations": [], "defaults_this_round": 0}
    result = diagnose([row])
    assert result["title"] == "本轮订单全部交付"
    assert "模式对比" in result["actions"][0]


def test_game_markdown_and_flat_export_contain_audit_content(db, rules):
    game = run_game(2, 42, "multi", db=db, rules=rules)
    summary = game["summary"]
    rounds = [dict(json.loads(r["settled_json"]), round=r["round"]) for r in db.round_rows(game["game_id"])]
    report = game_markdown(summary, rounds, db.decision_rows(game["game_id"]))
    assert game["game_id"] in report
    assert "模型来源：fake" in report
    assert report.count("### 第 ") == 6
    exported = round_rows(rounds, game["game_id"], "multi", 42)
    assert len(exported) == 2
    assert {"net_asset", "decision_latency_ms", "defaults"} <= exported[0].keys()


def test_existing_games_database_is_migrated(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE games(game_id TEXT PRIMARY KEY, seed INTEGER NOT NULL, mode TEXT NOT NULL, rounds INTEGER NOT NULL, created_at TEXT NOT NULL)")
    conn.execute("INSERT INTO games VALUES ('legacy',42,'multi',6,'now')")
    conn.commit(); conn.close()
    db = Database(path)
    assert db.games()[0]["llm_mode"] == "fake"
    db.close()

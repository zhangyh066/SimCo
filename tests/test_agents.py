import json

from simco.agents import AgentRunner
from simco.llm import FakeLLM


def context(db, rules, game_id):
    return {
        "game_id": game_id, "round": 1, "rules": rules,
        "inventory": db.latest_inventory(game_id), "previous_sales": {}, "current_prices": {},
        "history": [], "market": {"round": 1},
    }


def valid_market():
    return json.dumps({
        "pricing": [{"product_id": "P1", "price": 120}, {"product_id": "P2", "price": 180}],
        "ad_spend": 0, "rationale": "重试后合法",
    })


def test_invalid_output_retries_twice_then_succeeds(db, rules):
    game_id = db.create_game(1, "multi", 1, rules)
    llm = FakeLLM({"market": ["not-json", "{bad}"]})
    runner = AgentRunner(db, llm)
    body, decision_id = runner._run_role("market", context(db, rules, game_id))
    assert body.ad_spend == 0
    assert len(llm.calls) == 3
    events = db.conn.execute("SELECT event_type FROM events WHERE decision_id=? ORDER BY id", (decision_id,)).fetchall()
    assert [row[0] for row in events] == ["retry", "retry"]
    assert db.conn.execute("SELECT valid FROM decisions WHERE id=?", (decision_id,)).fetchone()[0] == 1


def test_invalid_output_uses_conservative_fallback(db, rules):
    game_id = db.create_game(1, "multi", 1, rules)
    llm = FakeLLM({"purchase": ["bad", "bad", "bad"]})
    runner = AgentRunner(db, llm)
    body, decision_id = runner._run_role("purchase", context(db, rules, game_id))
    assert body.purchase == []
    assert db.conn.execute("SELECT valid FROM decisions WHERE id=?", (decision_id,)).fetchone()[0] == 0
    assert db.conn.execute("SELECT COUNT(*) FROM events WHERE decision_id=?", (decision_id,)).fetchone()[0] == 4


def test_every_agent_queries_sql_each_round(db, rules):
    from simco.simulation import run_game

    result = run_game(rounds=1, seed=42, mode="multi", db=db, rules=rules)
    game_id = result["game_id"]
    rows = db.conn.execute(
        """SELECT decisions.role, COUNT(sql_logs.id) AS count FROM decisions
           JOIN sql_logs ON decisions.id=sql_logs.decision_id
           WHERE decisions.game_id=? GROUP BY decisions.role""", (game_id,)
    ).fetchall()
    assert {row["role"] for row in rows} == {"market", "purchase", "warehouse"}
    assert all(row["count"] >= 1 for row in rows)

import json, os, time
from pathlib import Path
from typing import Any, Callable
from .agents import AgentRunner
from .config import load_rules
from .db import Database
from .engine import Judge
from .llm import FakeLLM, OpenAICompatibleLLM
MODES = ("multi", "single", "fixed")
def run_game(rounds: int = 6, seed: int = 42, mode: str = "multi", db: Database | None = None,
             rules_path: str | Path | None = None, rules: dict[str, Any] | None = None,
             llm: Any | None = None, progress: Callable[[int, dict], None] | None = None) -> dict[str, Any]:
    if mode not in MODES: raise ValueError(f"mode 必须是 {MODES}")
    database = db or Database()
    rules = rules if rules is not None else load_rules(rules_path)
    llm = llm or (OpenAICompatibleLLM(database) if os.getenv("OPENAI_API_KEY") else FakeLLM())
    runner, judge = AgentRunner(database, llm), Judge(database, rules, seed)
    llm_mode = "openai" if isinstance(llm, OpenAICompatibleLLM) else "fixed" if mode == "fixed" else "fake"
    database.start_batch()
    game_id = database.create_game(seed, mode, rounds, rules, llm_mode)
    history, previous_sales, current_prices = [], {}, judge.prices.copy()
    rules_json = json.dumps(rules, ensure_ascii=False, sort_keys=True)
    try:
        for round_no in range(1, rounds + 1):
            market = judge.publish_market(game_id, round_no)
            context = {"game_id": game_id, "round": round_no, "rules": rules, "rules_json": rules_json,
                       "inventory": database.latest_inventory(game_id), "previous_sales": previous_sales,
                       "current_prices": current_prices, "history": history[-3:], "market": market}
            started = time.perf_counter()
            decisions, decision_ids = runner.decide(mode, context)
            settled = judge.settle(game_id, round_no, decisions, decision_ids, market, (time.perf_counter() - started) * 1000)
            history.append(settled)
            previous_sales, current_prices = settled["sales"], settled["prices"]
            if progress: progress(round_no, settled)
            if settled["bankrupt"]: break
    finally:
        database.flush(); database.conn.commit()
    return {"game_id": game_id, "mode": mode, "seed": seed, "summary": summarize_game(database, game_id)}
def summarize_game(db: Database, game_id: str) -> dict[str, Any]:
    game = db.conn.execute("SELECT * FROM games WHERE game_id=?", (game_id,)).fetchone()
    financials, rounds = db.latest_financials(game_id), db.round_rows(game_id)
    decisions = db.conn.execute("SELECT COUNT(*) count,COALESCE(AVG(valid),0) valid_rate,COALESCE(SUM(tokens),0) tokens FROM decisions WHERE game_id=?", (game_id,)).fetchone()
    latencies = [json.loads(row["settled_json"])["decision_latency_ms"] for row in rounds]
    sql = db.conn.execute("SELECT COUNT(*) queries,COALESCE(AVG(ok),0) success_rate FROM sql_logs JOIN decisions ON decisions.id=sql_logs.decision_id WHERE decisions.game_id=?", (game_id,)).fetchone()
    defaults, count = db.conn.execute("SELECT COUNT(*) FROM orders WHERE game_id=? AND defaulted=1", (game_id,)).fetchone()[0], len(rounds)
    return {"game_id": game_id, "mode": game["mode"], "seed": game["seed"], "llm_mode": game["llm_mode"], "rounds_completed": count,
            "decision_latency_ms": sum(latencies) / count if count else 0, "net_asset": financials["net_asset"],
            "defaults": defaults, "valid_rate": decisions["valid_rate"], "tokens_per_round": decisions["tokens"] / count if count else 0,
            "sql_queries_per_round": sql["queries"] / count if count else 0, "sql_success_rate": sql["success_rate"], "bankrupt": bool(financials["bankrupt"])}
def run_comparison(rounds: int, seed: int, db: Database, llm: Any | None = None,
                   progress: Callable[[str, int, dict], None] | None = None) -> list[dict[str, Any]]:
    results = []
    for mode in MODES:
        callback = (lambda round_no, settled, current=mode: progress(current, round_no, settled)) if progress else None
        result = run_game(rounds, seed, mode, db=db, llm=llm, progress=callback)
        result["round_rows"] = db.round_rows(result["game_id"])
        results.append(result)
    return results

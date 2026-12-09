import json, sqlite3, uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from .config import DEFAULT_DB
SCHEMA = """
CREATE TABLE IF NOT EXISTS games(game_id TEXT PRIMARY KEY, seed INTEGER NOT NULL, mode TEXT NOT NULL, rounds INTEGER NOT NULL, created_at TEXT NOT NULL, llm_mode TEXT NOT NULL DEFAULT 'fake');
CREATE TABLE IF NOT EXISTS rounds(game_id TEXT NOT NULL, round INTEGER NOT NULL, market_json TEXT NOT NULL, settled_json TEXT NOT NULL, PRIMARY KEY(game_id, round));
CREATE TABLE IF NOT EXISTS decisions(id INTEGER PRIMARY KEY AUTOINCREMENT, game_id TEXT NOT NULL, round INTEGER NOT NULL, role TEXT NOT NULL, body_json TEXT NOT NULL DEFAULT '{}', rationale TEXT NOT NULL DEFAULT '', latency_ms REAL NOT NULL DEFAULT 0, tokens INTEGER NOT NULL DEFAULT 0, valid INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sql_logs(id INTEGER PRIMARY KEY AUTOINCREMENT, decision_id INTEGER, sql TEXT NOT NULL, rows INTEGER NOT NULL, latency_ms REAL NOT NULL, ok INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS market_state(game_id TEXT NOT NULL, round INTEGER NOT NULL, product_id TEXT NOT NULL, market_size REAL NOT NULL, competitor_price REAL NOT NULL, demand INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(game_id, round, product_id));
CREATE TABLE IF NOT EXISTS inventory(game_id TEXT NOT NULL, round INTEGER NOT NULL, item_id TEXT NOT NULL, item_type TEXT NOT NULL, qty INTEGER NOT NULL, unit_value REAL NOT NULL, PRIMARY KEY(game_id, round, item_id));
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY AUTOINCREMENT, game_id TEXT NOT NULL, round INTEGER NOT NULL, product_id TEXT NOT NULL, qty INTEGER NOT NULL, delivered INTEGER NOT NULL, unit_price REAL NOT NULL, defaulted INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS financials(game_id TEXT NOT NULL, round INTEGER NOT NULL, cash REAL NOT NULL, receivables REAL NOT NULL, payables REAL NOT NULL, inventory_value REAL NOT NULL, net_asset REAL NOT NULL, bankrupt INTEGER NOT NULL, PRIMARY KEY(game_id, round));
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, decision_id INTEGER, round INTEGER NOT NULL, event_type TEXT NOT NULL, message TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS llm_cache(cache_key TEXT PRIMARY KEY, content TEXT NOT NULL, prompt_tokens INTEGER NOT NULL, completion_tokens INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_decisions_game ON decisions(game_id, round);
CREATE INDEX IF NOT EXISTS idx_sql_decision ON sql_logs(decision_id);
"""
class Database:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or DEFAULT_DB)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        if "llm_mode" not in {row[1] for row in self.conn.execute("PRAGMA table_info(games)")}: self.conn.execute("ALTER TABLE games ADD COLUMN llm_mode TEXT NOT NULL DEFAULT 'fake'")
        self.conn.execute("PRAGMA synchronous=OFF")
        self.batch = None
    def start_batch(self) -> None:
        self.batch = {"decisions": {}, "sql": [], "events": [], "next_id": self.conn.execute("SELECT COALESCE(MAX(id),0) FROM decisions").fetchone()[0] + 1}
    def flush(self) -> None:
        if self.batch is None: return
        batch, self.batch = self.batch, None
        self.conn.executemany("INSERT INTO decisions(id,game_id,round,role,body_json,rationale,latency_ms,tokens,valid) VALUES (?,?,?,?,?,?,?,?,?)", [
            (i, d["game_id"], d["round"], d["role"], d["body_json"], d["rationale"], d["latency_ms"], d["tokens"], d["valid"]) for i, d in batch["decisions"].items()])
        self.conn.executemany("INSERT INTO sql_logs(decision_id,sql,rows,latency_ms,ok) VALUES (?,?,?,?,?)", batch["sql"])
        self.conn.executemany("INSERT INTO events(decision_id,round,event_type,message) VALUES (?,?,?,?)", batch["events"])
    def close(self) -> None:
        self.flush(); self.conn.commit(); self.conn.close()
    @staticmethod
    def unit_value(item_id: str, rules: dict[str, Any]) -> float:
        if item_id in rules["materials"]: return float(rules["materials"][item_id]["standard_cost"])
        product = rules["products"][item_id]
        return product["labor_cost"] + sum(rules["materials"][m]["standard_cost"] * qty for m, qty in product["bom"].items())
    def create_game(self, seed: int, mode: str, rounds: int, rules: dict[str, Any], llm_mode: str = "fake") -> str:
        game_id, now = uuid.uuid4().hex[:12], datetime.now(timezone.utc).isoformat()
        self.conn.execute("INSERT INTO games(game_id,seed,mode,rounds,created_at,llm_mode) VALUES (?,?,?,?,?,?)", (game_id, seed, mode, rounds, now, llm_mode))
        self.conn.executemany("INSERT INTO market_state VALUES (?,0,?,?,?,0)", [(game_id, p, d["market_size"], d["reference_price"]) for p, d in rules["products"].items()])
        values = {item: self.unit_value(item, rules) for key in ("products", "materials") for item in rules[key]}
        initial = rules["initial_inventory"]
        rows = [(game_id, item, kind, qty, values[item]) for kind, key in (("product", "products"), ("material", "materials")) for item, qty in initial[key].items()]
        self.conn.executemany("INSERT INTO inventory VALUES (?,0,?,?,?,?)", rows)
        inventory_value, cash = sum(qty * values[item] for key in initial for item, qty in initial[key].items()), float(rules["game"]["initial_cash"])
        self.conn.execute("INSERT INTO financials VALUES (?,0,?,0,0,?,?,0)", (game_id, cash, inventory_value, cash + inventory_value))
        return game_id
    def begin_decision(self, game_id: str, round_no: int, role: str) -> int:
        if self.batch is not None:
            decision_id = self.batch["next_id"]
            self.batch["next_id"] += 1
            self.batch["decisions"][decision_id] = {"game_id": game_id, "round": round_no, "role": role, "body_json": "{}", "rationale": "", "latency_ms": 0, "tokens": 0, "valid": 0}
            return decision_id
        return self.conn.execute("INSERT INTO decisions(game_id,round,role) VALUES (?,?,?)", (game_id, round_no, role)).lastrowid
    def finish_decision(self, decision_id: int, body: dict, rationale: str, latency_ms: float, tokens: int, valid: bool) -> None:
        values = {"body_json": json.dumps(body, ensure_ascii=False), "rationale": rationale, "latency_ms": latency_ms, "tokens": tokens, "valid": int(valid)}
        if self.batch is not None and decision_id in self.batch["decisions"]: self.batch["decisions"][decision_id].update(values)
        else: self.conn.execute("UPDATE decisions SET body_json=?,rationale=?,latency_ms=?,tokens=?,valid=? WHERE id=?", (*values.values(), decision_id))
    def invalidate_decision(self, decision_id: int) -> None:
        if self.batch is not None and decision_id in self.batch["decisions"]: self.batch["decisions"][decision_id]["valid"] = 0
        else: self.conn.execute("UPDATE decisions SET valid=0 WHERE id=?", (decision_id,))
    def _log(self, kind: str, values: tuple, sql: str) -> None:
        if self.batch is not None: self.batch[kind].append(values)
        else: self.conn.execute(sql, values)
    def log_event(self, decision_id: int | None, round_no: int, event_type: str, message: str) -> None:
        self._log("events", (decision_id, round_no, event_type, message), "INSERT INTO events VALUES (NULL,?,?,?,?)")
    def log_sql(self, decision_id: int | None, sql: str, rows: int, latency_ms: float, ok: bool) -> None:
        self._log("sql", (decision_id, sql, rows, latency_ms, int(ok)), "INSERT INTO sql_logs VALUES (NULL,?,?,?,?,?)")
    def latest_financials(self, game_id: str) -> sqlite3.Row:
        return self.conn.execute("SELECT * FROM financials WHERE game_id=? ORDER BY round DESC LIMIT 1", (game_id,)).fetchone()
    def latest_inventory(self, game_id: str) -> dict[str, int]:
        latest = self.latest_financials(game_id)["round"]
        return {r["item_id"]: r["qty"] for r in self.conn.execute("SELECT item_id,qty FROM inventory WHERE game_id=? AND round=?", (game_id, latest))}
    def save_round(self, game_id: str, round_no: int, market: dict, settled: dict) -> None:
        self.conn.execute("INSERT INTO rounds VALUES (?,?,?,?)", (game_id, round_no, json.dumps(market, ensure_ascii=False), json.dumps(settled, ensure_ascii=False)))
    def games(self) -> list[dict]: return self.rows("SELECT * FROM games ORDER BY created_at DESC")
    def round_rows(self, game_id: str) -> list[dict]: return self.rows("SELECT * FROM rounds WHERE game_id=? ORDER BY round", (game_id,))
    def decision_rows(self, game_id: str) -> list[dict]: return self.rows("SELECT * FROM decisions WHERE game_id=? ORDER BY round,id", (game_id,))
    def rows(self, sql: str, params: tuple = ()) -> list[dict]: return [dict(row) for row in self.conn.execute(sql, params)]
    def cache_get(self, key: str) -> sqlite3.Row | None: return self.conn.execute("SELECT * FROM llm_cache WHERE cache_key=?", (key,)).fetchone()
    def cache_set(self, key: str, content: str, prompt_tokens: int, completion_tokens: int) -> None:
        self.conn.execute("INSERT OR REPLACE INTO llm_cache VALUES (?,?,?,?,?)", (key, content, prompt_tokens, completion_tokens, datetime.now(timezone.utc).isoformat()))

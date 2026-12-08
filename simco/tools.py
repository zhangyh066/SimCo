import re, sqlite3, time
from typing import Any
from .db import Database

WHITELIST = {"market_state", "inventory", "orders", "financials"}
FORBIDDEN = re.compile(r"(?i)\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|PRAGMA|ATTACH|REPLACE)\b")
TABLES = re.compile(r"(?i)\b(?:FROM|JOIN)\s+([A-Za-z_][A-Za-z0-9_]*)")

class ReadOnlySQLTools:
    def __init__(self, db: Database, decision_id: int | None = None):
        self.db, self.decision_id, self.rules, self.history = db, decision_id, {}, []
    def query(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        started = time.perf_counter()
        try:
            self._validate(sql)
            self.db.conn.execute("PRAGMA query_only=ON")
            try: result = [dict(row) for row in self.db.conn.execute(sql, params)]
            finally: self.db.conn.execute("PRAGMA query_only=OFF")
        except (ValueError, sqlite3.Error):
            self.db.log_sql(self.decision_id, sql, 0, (time.perf_counter() - started) * 1000, False)
            raise
        self.db.log_sql(self.decision_id, sql, len(result), (time.perf_counter() - started) * 1000, True)
        return result
    @staticmethod
    def _validate(sql: str) -> None:
        statement = sql.strip()
        if not re.match(r"(?is)^SELECT\b", statement) or FORBIDDEN.search(statement): raise ValueError("SQL 工具只允许只读 SELECT 查询。")
        if ";" in statement.rstrip(";"): raise ValueError("SQL 工具只允许单条语句。")
        tables = set(TABLES.findall(statement))
        if not tables or not tables.issubset(WHITELIST): raise ValueError(f"SQL 仅允许白名单表：{sorted(WHITELIST)}")
    def get_history(self, rounds: int = 3) -> list[dict[str, Any]]:
        return self.history[-rounds:] if rounds > 0 else []
    def get_rules(self, topic: str) -> dict[str, Any]:
        if topic not in {"products", "materials", "suppliers", "demand", "game"}: raise ValueError(f"未知规则主题：{topic}")
        return self.rules[topic]

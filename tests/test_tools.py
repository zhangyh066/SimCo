import pytest

from simco.tools import ReadOnlySQLTools


@pytest.mark.parametrize("sql", ["UPDATE financials SET cash=0", "DROP TABLE financials", "DELETE FROM orders"])
def test_write_statements_are_rejected_and_logged(db, rules, sql):
    game_id = db.create_game(1, "fixed", 1, rules)
    tools = ReadOnlySQLTools(db)
    with pytest.raises(ValueError):
        tools.query(sql)
    row = db.conn.execute("SELECT sql, ok FROM sql_logs WHERE sql=?", (sql,)).fetchone()
    assert row["ok"] == 0
    assert db.latest_financials(game_id)["cash"] == 20000


def test_select_is_read_only_and_whitelist_is_enforced(db, rules):
    game_id = db.create_game(1, "fixed", 1, rules)
    tools = ReadOnlySQLTools(db)
    rows = tools.query("SELECT * FROM financials WHERE game_id=?", (game_id,))
    assert len(rows) == 1
    with pytest.raises(ValueError):
        tools.query("SELECT * FROM games")
    with pytest.raises(ValueError):
        tools.query("SELECT * FROM missing_table")
    assert db.conn.execute("SELECT COUNT(*) FROM sql_logs").fetchone()[0] == 3

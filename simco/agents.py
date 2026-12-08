import json, time
from functools import lru_cache
from typing import Any, TypedDict
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError
from .config import ROOT
from .db import Database
from .llm import FakeLLM
from .models import SCHEMA_JSON, SCHEMAS, DecisionModel, empty_decision, split_single
from .strategies import fixed_decisions
from .tools import ReadOnlySQLTools
TOPICS = {"market": ("products", "demand", "game"), "purchase": ("products", "materials", "suppliers", "game"),
          "warehouse": ("products", "materials", "game"), "single": ("products", "materials", "suppliers", "demand", "game")}
@lru_cache(maxsize=16)
def prompt_for(role: str, rules_json: str) -> str:
    rules, skill = json.loads(rules_json), (ROOT / "skills" / f"{role}.md").read_text(encoding="utf-8")
    injected = {topic: rules[topic] for topic in TOPICS[role]}; return f"{skill}\nJSON Schema:\n{SCHEMA_JSON[role]}\n强制业务规则:\n{json.dumps(injected, ensure_ascii=False)}"
GraphState = TypedDict("GraphState", {"context": dict, "outputs": dict, "decision_ids": dict})
class AgentRunner:
    def __init__(self, db: Database, llm: Any | None = None):
        self.db, self.llm, self.graphs = db, llm or FakeLLM(), {}
    def _build_graph(self, roles: tuple[str, ...]):
        graph = StateGraph(GraphState)
        for role in roles: graph.add_node(role, self._role_node(role))
        for previous, role in zip((START, *roles), roles): graph.add_edge(previous, role)
        graph.add_edge(roles[-1], END)
        return graph.compile()
    def _role_node(self, role: str):
        def node(state: dict) -> dict:
            body, decision_id = self._run_role(role, state["context"])
            return {"outputs": {**state["outputs"], role: body}, "decision_ids": {**state["decision_ids"], role: decision_id}}
        return node
    def _query_snapshot(self, role: str, tools: ReadOnlySQLTools, context: dict) -> dict[str, Any]:
        game_id, round_no = context["game_id"], context["round"]
        queries = {"financials": ("SELECT * FROM financials WHERE game_id=? ORDER BY round DESC LIMIT 1", (game_id,))}
        offline = isinstance(self.llm, FakeLLM) and not self.llm.responses
        if role in ("market", "single") and not offline: queries["market"] = ("SELECT * FROM market_state WHERE game_id=? AND round=? ORDER BY product_id", (game_id, round_no - 1))
        if role != "market" and not offline: queries["inventory"] = ("SELECT * FROM inventory WHERE game_id=? AND round=(SELECT MAX(round) FROM inventory WHERE game_id=?) ORDER BY item_id", (game_id, game_id))
        if role in ("warehouse", "single") and not offline: queries["orders"] = ("SELECT * FROM orders WHERE game_id=? AND round>=? ORDER BY id", (game_id, max(1, round_no - 2)))
        return {name: tools.query(sql, params) for name, (sql, params) in queries.items()}
    def _run_role(self, role: str, context: dict) -> tuple[DecisionModel, int]:
        started = time.perf_counter()
        decision_id = self.db.begin_decision(context["game_id"], context["round"], role)
        tools = ReadOnlySQLTools(self.db, decision_id)
        tools.rules, tools.history = context["rules"], context.get("history", [])
        snapshot = self._query_snapshot(role, tools, context)
        rules_json = context.get("rules_json") or json.dumps(context["rules"], ensure_ascii=False, sort_keys=True)
        prompt = prompt_for(role, rules_json)
        llm_context = {**context, "state": context, "sql_snapshot": snapshot, "history": tools.get_history(3)}
        body, succeeded, tokens, errors = None, False, 0, []
        for attempt in range(3):
            result = self.llm.complete(role, prompt, {**llm_context, "validation_errors": errors})
            tokens += result.tokens
            try:
                body = SCHEMAS[role].model_validate(result.parsed) if result.parsed is not None else SCHEMAS[role].model_validate_json(result.content)
                succeeded = True
                break
            except ValidationError as exc:
                errors.append(f"第 {attempt + 1} 次输出非法：{exc}")
                self.db.log_event(decision_id, context["round"], "retry", errors[-1])
        if body is None:
            body = empty_decision(role, context)
            self.db.log_event(decision_id, context["round"], "fallback", "两次重试后仍非法，采用保守默认策略")
        self.db.finish_decision(decision_id, body.model_dump(), body.rationale, (time.perf_counter() - started) * 1000, tokens, succeeded)
        return body, decision_id
    def decide(self, mode: str, context: dict) -> tuple[dict[str, DecisionModel], dict[str, int]]:
        if mode == "fixed": return self._fixed(context)
        if isinstance(self.llm, FakeLLM) and not self.llm.responses:
            roles = ("market", "purchase", "warehouse") if mode == "multi" else ("single",)
            results = {role: self._run_role(role, context) for role in roles}
            outputs = {role: value[0] for role, value in results.items()}
            ids = {role: value[1] for role, value in results.items()}
        else:
            if mode not in self.graphs: self.graphs[mode] = self._build_graph(("market", "purchase", "warehouse") if mode == "multi" else ("single",))
            result = self.graphs[mode].invoke({"context": context, "outputs": {}, "decision_ids": {}})
            outputs, ids = result["outputs"], result["decision_ids"]
        if mode == "single": return split_single(outputs["single"]), {role: ids["single"] for role in TOPICS if role != "single"}
        return outputs, ids
    def _fixed(self, context: dict) -> tuple[dict[str, DecisionModel], dict[str, int]]:
        outputs, ids = {}, {}
        for role, raw in fixed_decisions(context).items():
            started = time.perf_counter()
            decision_id = self.db.begin_decision(context["game_id"], context["round"], role)
            ReadOnlySQLTools(self.db, decision_id).query("SELECT * FROM financials WHERE game_id=? ORDER BY round DESC LIMIT 1", (context["game_id"],))
            body = SCHEMAS[role].model_validate(raw)
            self.db.finish_decision(decision_id, body.model_dump(), body.rationale, (time.perf_counter() - started) * 1000, 0, True)
            outputs[role], ids[role] = body, decision_id
        return outputs, ids

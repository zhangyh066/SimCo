import json, os
import pandas as pd
import streamlit as st
from simco.config import DEFAULT_DB, ROOT
from simco.db import Database
from simco.llm import FakeLLM
from simco.report import MODE_NAMES
from simco.simulation import MODES, run_game, summarize_game
st.set_page_config(page_title="SimCo 经营模拟", layout="wide"); st.markdown(f"<style>{(ROOT / 'assets' / 'simco.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)

@st.cache_resource
def get_database(path: str) -> Database: return Database(path)
with st.sidebar:
    st.header("对局控制")
    db = get_database(st.text_input("SQLite 路径", str(DEFAULT_DB)))
    mode = st.selectbox("模式", MODES, format_func=MODE_NAMES.get)
    rounds = st.number_input("计划轮数", 1, 30, 6)
    seed = st.number_input("随机种子", min_value=0, value=42, step=1)
    real = st.checkbox("使用真实 LLM", disabled=not os.getenv("OPENAI_API_KEY"))
    if not os.getenv("OPENAI_API_KEY"): st.caption("未配置 API Key，使用可复现 FakeLLM。")
    if st.button("运行新对局", type="primary", use_container_width=True):
        bar = st.progress(0.0, text="准备对局")
        def progress(round_no: int, settled: dict) -> None: bar.progress(round_no / rounds, text=f"第 {round_no} 轮｜净资产 {settled['net_asset']:,.0f}｜累计违约 {settled['cumulative_defaults']}")
        with st.spinner("Agent 决策与裁判结算中…"):
            result = run_game(int(rounds), int(seed), mode, db=db, llm=None if real else FakeLLM(), progress=progress)
        st.session_state["selected_game"] = result["game_id"]
        bar.empty()
        st.success(f"对局完成：{result['game_id']}")
    games = db.games()
    if not games:
        st.info("暂无对局，请先运行。"); st.stop()
    ids = [game["game_id"] for game in games]
    selected = st.session_state.get("selected_game", ids[0])
    game_id = st.selectbox("历史对局", ids, index=ids.index(selected if selected in ids else ids[0]),
                           format_func=lambda gid: next(f"{gid} · {MODE_NAMES[g['mode']]} · seed {g['seed']} · {g['created_at'][:19]}" for g in games if g["game_id"] == gid))
    st.session_state["selected_game"] = game_id
summary = summarize_game(db, game_id)
rows = db.round_rows(game_id)
data = [{"round": row["round"], "market": json.loads(row["market_json"]), "settled": json.loads(row["settled_json"])} for row in rows]
if not data:
    st.warning("该对局没有已结算轮次。"); st.stop()
latest = data[-1]["settled"]
st.markdown(f"""<header class="simco-header"><div><div class="simco-brand">SimCo</div><div class="simco-subtitle">多角色经营决策与逐轮结算</div></div><div class="simco-game">当前对局<strong>{game_id} · {MODE_NAMES[summary['mode']]} · 种子 {summary['seed']}</strong></div></header>""", unsafe_allow_html=True)
steps = [("市场", f"广告 ¥{latest['ad_spend']:,.0f}"), ("采购", f"{len(latest['purchases'])} 个批次"), ("仓库", f"生产 {sum(latest['production'].values())} 件"), ("裁判", f"交付 {sum(latest['sales'].values())} / 需求 {sum(latest['demand'].values())}")]
flow = "".join(f'<div class="flow-step"><span class="flow-number">{i}</span><span class="flow-name">{name}</span><div class="flow-detail">{detail}</div></div>' for i, (name, detail) in enumerate(steps, 1))
st.markdown(f'<section class="flow-band" aria-label="最新一轮经营流程">{flow}</section>', unsafe_allow_html=True)
values = [("期末净资产", f"¥{summary['net_asset']:,.2f}"), ("完成轮数", summary["rounds_completed"]),
          ("累计违约", summary["defaults"]), ("决策合法率", f"{summary['valid_rate']:.1%}"),
          ("决策耗时/轮", f"{summary['decision_latency_ms']:.3f} ms"), ("Token/轮", f"{summary['tokens_per_round']:.0f}")]
for column, (label, value) in zip(st.columns(6), values): column.metric(label, value)
if summary["bankrupt"]: st.error("该企业已因累计 3 次订单违约破产，对局提前结束。")
st.subheader("经营趋势")
index = pd.Index([item["round"] for item in data], name="轮次")
def series(field: str) -> pd.DataFrame: return pd.DataFrame({key: [item["settled"][field].get(key, 0) for item in data] for key in data[-1]["settled"][field]}, index=index)
charts = [("产品价格", series("prices")), ("销量", series("sales")), ("期末库存（原料 + 产成品）", series("inventory")),
          ("现金与净资产", pd.DataFrame({label: [item["settled"][key] for item in data] for label, key in (("现金", "cash"), ("净资产", "net_asset"), ("应收", "receivables"), ("应付", "payables"))}, index=index))]
for i in range(0, 4, 2):
    for column, (title, frame) in zip(st.columns(2), charts[i:i + 2]):
        column.line_chart(frame, height=250, color=["#007C83", "#D99A2B", "#4B6E8C", "#A7B8C5"][:len(frame.columns)])
        column.caption(title)
st.subheader("逐轮回放")
selected_round = st.slider("选择轮次", 1, len(data), len(data))
settled = data[selected_round - 1]["settled"]
values = [("需求", sum(settled["demand"].values())), ("交付", sum(settled["sales"].values())),
          ("收入", f"¥{settled['revenue']:,.2f}"), ("现金", f"¥{settled['cash']:,.2f}"), ("本轮违约", settled["defaults_this_round"])]
for column, (label, value) in zip(st.columns(5), values): column.metric(label, value)
tabs = st.tabs(["Agent 决策", "结算明细", "SQL 日志", "重试与拦截"])
with tabs[0]:
    decisions = db.rows("SELECT * FROM decisions WHERE game_id=? AND round=? ORDER BY id", (game_id, selected_round))
    for decision in decisions:
        title = f"{decision['role']} · {'合法' if decision['valid'] else '非法/降级'} · {decision['latency_ms']:.3f} ms · {decision['tokens']} tokens"
        with st.expander(title, expanded=True):
            st.write(decision["rationale"])
            st.json(json.loads(decision["body_json"]))
with tabs[1]:
    for column, key, caption in zip(st.columns(2), ("orders", "purchases"), ("订单与交付", "采购与运费")):
        column.dataframe(pd.DataFrame(settled[key]), use_container_width=True, hide_index=True)
        column.caption(caption)
    st.json({"生产": settled["production"], "期末库存": settled["inventory"], "裁判拦截": settled["violations"]})
queries = {"sql": """SELECT sql_logs.id,decisions.role,sql_logs.sql,sql_logs.rows,sql_logs.latency_ms,sql_logs.ok
                     FROM sql_logs JOIN decisions ON decisions.id=sql_logs.decision_id
                     WHERE decisions.game_id=? AND decisions.round=? ORDER BY sql_logs.id""",
           "event": """SELECT events.id,decisions.role,events.event_type,events.message FROM events
                       LEFT JOIN decisions ON decisions.id=events.decision_id
                       WHERE decisions.game_id=? AND events.round=? ORDER BY events.id"""}
for tab, kind in zip(tabs[2:], ("sql", "event")):
    with tab:
        records = db.rows(queries[kind], (game_id, selected_round))
        if records: st.dataframe(pd.DataFrame(records), use_container_width=True, hide_index=True)
        else: st.success("本轮没有记录。")

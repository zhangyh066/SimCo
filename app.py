import json, os
import pandas as pd
import streamlit as st
from simco.config import DEFAULT_DB, ROOT
from simco.db import Database
from simco.insights import diagnose, game_markdown, round_rows
from simco.llm import FakeLLM
from simco.report import MODE_NAMES, aggregate, markdown_report
from simco.simulation import MODES, run_comparison, run_game, summarize_game

st.set_page_config(page_title="SimCo 经营模拟", layout="wide")
st.markdown(f"<style>{(ROOT / 'assets' / 'simco.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)
MODE_HELP = {"multi": "市场、采购、仓库依次决策，适合观察分工与审计。", "single": "一个 Agent 同时给出全部决策，用作能力基线。", "fixed": "不改价，按上期销量采购和生产，用作规则基线。"}
SOURCE_NAMES = {"fake": "离线演示", "openai": "真实模型", "fixed": "规则策略"}


@st.cache_resource
def get_database(path: str) -> Database: return Database(path)


def show_header(detail: str = "多角色经营决策与逐轮结算") -> None:
    st.markdown(f'<header class="simco-header"><div><div class="simco-brand">SimCo</div><div class="simco-subtitle">多角色经营决策与逐轮结算</div></div><div class="simco-game">{detail}</div></header>', unsafe_allow_html=True)


def show_failure(action: str, exc: Exception) -> None:
    st.error(f"{action}未完成。请检查模型配置、网络和数据库路径；已完成的对局仍保留在历史记录中。")
    st.caption(f"技术原因：{type(exc).__name__}: {exc}")


with st.sidebar:
    st.header("对局控制")
    db_path = st.text_input("SQLite 路径", str(DEFAULT_DB))
    db = get_database(db_path)
    mode = st.selectbox("决策模式", MODES, format_func=MODE_NAMES.get)
    st.caption(MODE_HELP[mode])
    rounds = int(st.number_input("计划轮数", 1, 30, 6))
    seed = int(st.number_input("随机种子", min_value=0, value=42, step=1))
    real = st.checkbox("使用真实 LLM", disabled=not os.getenv("OPENAI_API_KEY"))
    if not os.getenv("OPENAI_API_KEY"): st.caption("未配置 API Key，当前使用可复现 FakeLLM。")
    if st.button("运行新对局", type="primary", use_container_width=True):
        bar = st.progress(0.0, text="准备对局")
        def progress(round_no: int, settled: dict) -> None: bar.progress(round_no / rounds, text=f"第 {round_no} 轮｜净资产 {settled['net_asset']:,.0f}｜累计违约 {settled['cumulative_defaults']}")
        try:
            result = run_game(rounds, seed, mode, db=db, llm=None if real else FakeLLM(), progress=progress)
            st.session_state["selected_game"] = result["game_id"]
            st.success(f"对局完成：{result['game_id']}")
        except Exception as exc: show_failure("对局", exc)
        finally: bar.empty()
    if st.button("运行三模式对比", use_container_width=True):
        bar = st.progress(0.0, text="使用相同种子运行三种模式")
        def compare_progress(current: str, round_no: int, settled: dict) -> None: bar.progress((MODES.index(current) * rounds + round_no) / (rounds * 3), text=f"{MODE_NAMES[current]} · 第 {round_no} 轮")
        try:
            results = run_comparison(rounds, seed, db, llm=None if real else FakeLLM(), progress=compare_progress)
            st.session_state["comparison"] = {"db_path": db_path, "results": results, "rounds": rounds, "seed": seed}
            st.success("三模式对比已完成，请打开“模式对比”。")
        except Exception as exc: show_failure("对比", exc)
        finally: bar.empty()
    games = db.games()
    if games:
        ids = [game["game_id"] for game in games]
        selected = st.session_state.get("selected_game", ids[0])
        game_id = st.selectbox("历史对局", ids, index=ids.index(selected if selected in ids else ids[0]), format_func=lambda gid: next(f"{gid} · {MODE_NAMES[g['mode']]} · {SOURCE_NAMES[g['llm_mode']]} · 种子 {g['seed']}" for g in games if g["game_id"] == gid))
        st.session_state["selected_game"] = game_id

if not games:
    show_header("从一局可复现的模拟开始")
    st.markdown("""<section class="empty-guide"><h2>先运行，再比较，最后复盘</h2><p>SimCo 会使用模拟企业经营数据，不连接真实公司。</p><ol><li>在左侧选择“多 Agent”，保持种子 42。</li><li>点击“运行新对局”，查看六轮定价、采购、生产与交付。</li><li>点击“运行三模式对比”，判断分工是否真的改善结果。</li></ol><p>没有 API Key 也能完整体验；所有数字均为离线演示。</p></section>""", unsafe_allow_html=True)
    st.stop()

summary = summarize_game(db, game_id)
data = [dict(json.loads(row["settled_json"]), round=row["round"]) for row in db.round_rows(game_id)]
if not data:
    st.warning("该对局没有已结算轮次。请重新运行一局。"); st.stop()
show_header(f'当前对局<strong>{game_id}<br>{MODE_NAMES[summary["mode"]]} · {SOURCE_NAMES[summary["llm_mode"]]} · 种子 {summary["seed"]}</strong>')
page_tabs = st.tabs(["单局经营", "模式对比"])

with page_tabs[0]:
    latest = data[-1]
    steps = [("市场", f"广告 ¥{latest['ad_spend']:,.0f}"), ("采购", f"{len(latest['purchases'])} 个批次"), ("仓库", f"生产 {sum(latest['production'].values())} 件"), ("裁判", f"交付 {sum(latest['sales'].values())} / 需求 {sum(latest['demand'].values())}")]
    flow = "".join(f'<div class="flow-step"><span class="flow-number">{i}</span><span class="flow-name">{name}</span><div class="flow-detail">{detail}</div></div>' for i, (name, detail) in enumerate(steps, 1))
    st.markdown(f'<section class="flow-band" aria-label="最新一轮经营流程">{flow}</section>', unsafe_allow_html=True)
    values = [("期末净资产", f"¥{summary['net_asset']:,.2f}"), ("完成轮数", summary["rounds_completed"]), ("累计违约", summary["defaults"]), ("决策合法率", f"{summary['valid_rate']:.1%}"), ("决策耗时/轮", f"{summary['decision_latency_ms']:.3f} ms"), ("Token/轮", f"{summary['tokens_per_round']:.0f}")]
    for column, (label, value) in zip(st.columns(6), values): column.metric(label, value)
    diagnosis = diagnose(data)
    st.markdown(f'<section class="diagnosis"><h3>{diagnosis["title"]}</h3><p>{diagnosis["summary"]}</p></section>', unsafe_allow_html=True)
    st.markdown("**下一步建议**")
    for action in diagnosis["actions"]: st.write(action)
    if summary["bankrupt"]: st.error("对局已按规则提前结束。可以先复盘缺货产品，再用相同种子运行对比。")
    decisions = db.decision_rows(game_id)
    export_rows = round_rows(data, game_id, summary["mode"], summary["seed"])
    col1, col2 = st.columns(2)
    col1.download_button("下载经营简报", game_markdown(summary, data, decisions), f"simco-{game_id}.md", "text/markdown", use_container_width=True)
    col2.download_button("下载逐轮 CSV", pd.DataFrame(export_rows).to_csv(index=False).encode("utf-8-sig"), f"simco-{game_id}.csv", "text/csv", use_container_width=True)

    st.subheader("经营趋势")
    index = pd.Index([item["round"] for item in data], name="轮次")
    def series(field: str) -> pd.DataFrame: return pd.DataFrame({key: [item[field].get(key, 0) for item in data] for key in data[-1][field]}, index=index)
    charts = [("产品价格", series("prices")), ("销量", series("sales")), ("期末库存（原料 + 产成品）", series("inventory")), ("现金与净资产", pd.DataFrame({label: [item[key] for item in data] for label, key in (("现金", "cash"), ("净资产", "net_asset"), ("应收", "receivables"), ("应付", "payables"))}, index=index))]
    for i in range(0, 4, 2):
        for column, (title, frame) in zip(st.columns(2), charts[i:i + 2]):
            column.line_chart(frame, height=250, color=["#007C83", "#D99A2B", "#4B6E8C", "#A7B8C5"][:len(frame.columns)])
            column.caption(title)

    st.subheader("逐轮回放")
    selected_round = st.slider("选择轮次", 1, len(data), len(data))
    settled = data[selected_round - 1]
    values = [("需求", sum(settled["demand"].values())), ("交付", sum(settled["sales"].values())), ("收入", f"¥{settled['revenue']:,.2f}"), ("现金", f"¥{settled['cash']:,.2f}"), ("本轮违约", settled["defaults_this_round"])]
    for column, (label, value) in zip(st.columns(5), values): column.metric(label, value)
    tabs = st.tabs(["Agent 决策", "结算明细", "SQL 日志", "重试与拦截"])
    with tabs[0]:
        for decision in [row for row in decisions if row["round"] == selected_round]:
            title = f"{decision['role']} · {'合法' if decision['valid'] else '非法/降级'} · {decision['latency_ms']:.3f} ms · {decision['tokens']} tokens"
            with st.expander(title, expanded=True):
                st.write(decision["rationale"])
                st.json(json.loads(decision["body_json"]))
    with tabs[1]:
        for column, key, caption in zip(st.columns(2), ("orders", "purchases"), ("订单与交付", "采购与运费")):
            column.dataframe(pd.DataFrame(settled[key]), use_container_width=True, hide_index=True)
            column.caption(caption)
        st.json({"生产": settled["production"], "期末库存": settled["inventory"], "裁判拦截": settled["violations"]})
    queries = {"sql": """SELECT sql_logs.id,decisions.role,sql_logs.sql,sql_logs.rows,sql_logs.latency_ms,sql_logs.ok FROM sql_logs JOIN decisions ON decisions.id=sql_logs.decision_id WHERE decisions.game_id=? AND decisions.round=? ORDER BY sql_logs.id""", "event": """SELECT events.id,decisions.role,events.event_type,events.message FROM events LEFT JOIN decisions ON decisions.id=events.decision_id WHERE decisions.game_id=? AND events.round=? ORDER BY events.id"""}
    for tab, kind in zip(tabs[2:], ("sql", "event")):
        with tab:
            records = db.rows(queries[kind], (game_id, selected_round))
            if records: st.dataframe(pd.DataFrame(records), use_container_width=True, hide_index=True)
            else: st.success("本轮没有记录。")

with page_tabs[1]:
    st.subheader("相同条件，不同决策方式")
    st.write("三种模式使用相同种子、规则和轮数。对比同时保留经营结果与工程成本，避免只看净资产。")
    comparison = st.session_state.get("comparison")
    if not comparison or comparison["db_path"] != db_path:
        st.info("点击左侧“运行三模式对比”生成结果。真实模型会复用缓存；固定策略不调用模型。")
    else:
        results = comparison["results"]
        rows = aggregate(results)
        table = [{"模式": MODE_NAMES[r["mode"]], "净资产": round(r["net_asset"], 2), "违约": round(r["defaults"]), "合法率": f"{r['valid_rate']:.1%}", "决策耗时(ms)": round(r["decision_latency_ms"], 3), "Token/轮": round(r["tokens_per_round"]), "完成轮数": next(x["summary"]["rounds_completed"] for x in results if x["mode"] == r["mode"])} for r in rows]
        st.dataframe(pd.DataFrame(table), use_container_width=True, hide_index=True)
        trend = []
        for result in results:
            for raw in result["round_rows"]:
                row = dict(json.loads(raw["settled_json"]), round=raw["round"])
                trend.append({"轮次": row["round"], "模式": MODE_NAMES[result["mode"]], "净资产": row["net_asset"]})
        st.line_chart(pd.DataFrame(trend).pivot(index="轮次", columns="模式", values="净资产"), color=["#007C83", "#D99A2B", "#4B6E8C"])
        st.caption(f"对比条件：{comparison['rounds']} 轮，种子 {comparison['seed']}。破产对局按裁判规则提前结束，曲线只展示已完成轮次。")
        export_rows = [row for result in results for row in round_rows([dict(json.loads(r["settled_json"]), round=r["round"]) for r in result["round_rows"]], result["game_id"], result["mode"], comparison["seed"])]
        col1, col2 = st.columns(2)
        col1.download_button("下载对比报告", markdown_report(results, comparison["rounds"], [comparison["seed"]]), f"simco-comparison-{comparison['seed']}.md", "text/markdown", use_container_width=True)
        col2.download_button("下载对比 CSV", pd.DataFrame(export_rows).to_csv(index=False).encode("utf-8-sig"), f"simco-comparison-{comparison['seed']}.csv", "text/csv", use_container_width=True)

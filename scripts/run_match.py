import argparse, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from simco.config import DEFAULT_DB
from simco.db import Database
from simco.llm import FakeLLM, OpenAICompatibleLLM
from simco.report import MODE_NAMES, aggregate, write_report
from simco.simulation import MODES, run_game

def main() -> None:
    parser = argparse.ArgumentParser(description="运行 SimCo 三模式经营对比")
    parser.add_argument("--rounds", type=int, default=6)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--seeds", type=int, nargs="+")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--output", type=Path, default=ROOT / "docs" / "match_report.md")
    parser.add_argument("--real-llm", action="store_true")
    args = parser.parse_args()
    if args.rounds < 1: parser.error("--rounds 必须大于 0")
    seeds = args.seeds or [args.seed]
    db = Database(args.db)
    llm = OpenAICompatibleLLM(db) if args.real_llm else FakeLLM()
    results = []
    try:
        for seed in seeds:
            for mode in MODES:
                result = run_game(args.rounds, seed, mode, db=db, llm=llm)
                result["round_rows"] = db.round_rows(result["game_id"])
                results.append(result)
                row = result["summary"]
                print(f"{MODE_NAMES[mode]} seed={seed} rounds={row['rounds_completed']} net_asset={row['net_asset']:.2f} defaults={row['defaults']} valid={row['valid_rate']:.1%}")
        write_report(args.output, results, args.rounds, seeds)
        print(json.dumps(aggregate(results), ensure_ascii=False, indent=2))
        print(f"报告：{args.output}")
    finally: db.close()

if __name__ == "__main__": main()

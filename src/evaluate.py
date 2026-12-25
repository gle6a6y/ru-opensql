"""Оценка предсказаний text-to-SQL.

Пример:
  python src/evaluate.py --split test --predictions results/qwen_zero_shot_test.jsonl \
      --out-prefix results/qwen_zero_shot_test
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from eval_utils import aggregate, evaluate_records, load_jsonl, save_jsonl  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_predictions(path):
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    if path.endswith(".json"):
        d = json.load(open(path, encoding="utf-8"))
        return {str(k): (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)) for k, v in d.items()}
    preds = {}
    for item in load_jsonl(path):
        rid = str(item.get("id"))
        if "raw_output" in item:
            preds[rid] = item["raw_output"]
        elif "prediction" in item:
            preds[rid] = item["prediction"]
        elif "predicted_sql" in item:
            preds[rid] = item["predicted_sql"]
        elif "sql" in item:
            preds[rid] = item["sql"]
        else:
            raise ValueError(f"no prediction field in {item}")
    return preds


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="test", help="test | dev | train | путь к jsonl")
    ap.add_argument("--predictions", required=True)
    ap.add_argument("--out-prefix", required=True)
    args = ap.parse_args()

    if os.path.exists(args.split):
        split_path = args.split
    else:
        split_path = os.path.join(ROOT, "data", args.split + ".jsonl")
    records = load_jsonl(split_path)
    preds = load_predictions(args.predictions)
    per = evaluate_records(records, preds)
    agg = aggregate(per)

    os.makedirs(os.path.dirname(os.path.abspath(args.out_prefix)), exist_ok=True)
    with open(args.out_prefix + ".metrics.json", "w", encoding="utf-8") as f:
        json.dump(agg, f, ensure_ascii=False, indent=1)
    save_jsonl(args.out_prefix + ".per_example.jsonl", per)

    print(f"n={agg['n']}  EA={agg['execution_accuracy']:.3f}  "
          f"CI95={agg['execution_accuracy_ci95']}  valid={agg['valid_sql_rate']:.3f}  "
          f"EM={agg['exact_match']:.3f}")
    print("by db:", {k: v["acc"] for k, v in agg["by_db"].items()})
    print("by difficulty:", {k: v["acc"] for k, v in agg["by_difficulty"].items()})
    bad = [x for x in per if not x["match"]]
    print(f"errors: {len(bad)}; valid-but-wrong: {sum(1 for x in bad if x['valid_sql'])}; invalid: {sum(1 for x in bad if not x['valid_sql'])}")
    for x in bad[:10]:
        print(" -", x["id"], x["db_id"], x["question"][:70], "| err:", (x["error"] or "")[:90])


if __name__ == "__main__":
    main()

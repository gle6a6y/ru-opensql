"""Финальная проверка датасета: исполняемость gold SQL, непустой результат, дубли, сплиты."""
import json
import os
import sqlite3
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from eval_utils import run_sql  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
DBS = os.path.join(DATA, "databases")

items = [json.loads(l) for l in open(os.path.join(DATA, "dataset.jsonl"), encoding="utf-8") if l.strip()]
errors = []
seen = {}
for x in items:
    q = x["question"].strip()
    if q in seen:
        errors.append(f"duplicate question {x['id']} vs {seen[q]}")
    seen[q] = x["id"]
    res = run_sql(os.path.join(DBS, x["db_id"] + ".sqlite"), x["sql"])
    if not res["ok"]:
        errors.append(f"{x['id']}: {res['error']}")
    elif len(res["rows"]) == 0:
        errors.append(f"{x['id']}: empty result")
    if x["split"] not in ("train", "dev", "test"):
        errors.append(f"{x['id']}: bad split")

# сверим split-файлы с dataset.jsonl
for split in ("train", "dev", "test"):
    sub = [json.loads(l) for l in open(os.path.join(DATA, split + ".jsonl"), encoding="utf-8") if l.strip()]
    ids_a = sorted(x["id"] for x in items if x["split"] == split)
    ids_b = sorted(x["id"] for x in sub)
    if ids_a != ids_b:
        errors.append(f"split mismatch {split}")

summary = {
    "n": len(items),
    "by_split": dict(Counter(x["split"] for x in items)),
    "by_db": dict(Counter(x["db_id"] for x in items)),
    "by_difficulty": dict(Counter(x["difficulty"] for x in items)),
    "gold_sql_ok": len(items) - len(errors),
    "errors": errors,
    "checks": "JSON parse, unique questions, gold SQL executes, non-empty result, split files match dataset",
}
json.dump(summary, open(os.path.join(DATA, "validation_summary.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(summary, ensure_ascii=False, indent=1))

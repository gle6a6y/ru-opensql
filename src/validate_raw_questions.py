"""Проверяет сырые вопросы: JSON, уникальность, выполнимость SQL, непустой результат."""
import json
import os
import re
import sqlite3
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QDIR = os.path.join(ROOT, "data", "questions")
DBS = os.path.join(ROOT, "data", "databases")


def load_questions():
    items = []
    for fn in ("ngpt.jsonl", "metro.jsonl", "ridership.jsonl", "tariffs.jsonl"):
        path = os.path.join(QDIR, fn)
        if not os.path.exists(path):
            continue
        for i, line in enumerate(open(path, encoding="utf-8"), 1):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception as e:
                print(f"JSON ERROR {fn}:{i}: {e}")
                continue
            obj["_src"] = f"{fn}:{i}"
            items.append(obj)
    return items


def main():
    items = load_questions()
    print("total", len(items))
    seen_q = {}
    bad = 0
    rows_summary = []
    for it in items:
        q = it.get("question", "").strip()
        sql = it.get("sql", "").strip()
        db = it.get("db_id")
        if q in seen_q:
            print("DUP QUESTION:", it["_src"], "also", seen_q[q], "|", q)
            bad += 1
        seen_q[q] = it["_src"]
        try:
            conn = sqlite3.connect(os.path.join(DBS, db + ".sqlite"))
            cur = conn.execute(sql)
            rows = cur.fetchall()
            conn.close()
        except Exception as e:
            print("SQL ERROR:", it["_src"], "|", q, "|", e)
            bad += 1
            continue
        if len(rows) == 0:
            print("EMPTY RESULT:", it["_src"], "|", q)
            bad += 1
            continue
        if len(rows) > 3000:
            print("HUGE RESULT:", it["_src"], len(rows), "|", q)
        rows_summary.append((it["_src"], db, q, len(rows), rows[:4]))
    print("checked", len(items), "bad", bad)
    print("--- samples (first 200) ---")
    for src, db, q, n, sample in rows_summary:
        print(f"{src} [{n} rows] {q[:100]} -> {str(sample)[:160]}")


if __name__ == "__main__":
    main()

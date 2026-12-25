"""Утилиты оценки text-to-SQL: извлечение SQL, исполнение, сравнение результатов, метрики."""
import json
import os
import random
import re
import sqlite3
import time
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB_DIR = os.path.join(ROOT, "data", "databases")


def load_jsonl(path):
    items = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                items.append(json.loads(line))
    return items


def save_jsonl(path, items):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for x in items:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")


SQL_BLOCK_RE = re.compile(r"```(?:sql|sqlite)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def extract_sql(text):
    """Достаёт SQL из ответа модели: код-блок, префикс SQL:, лишние пояснения."""
    if text is None:
        return ""
    s = str(text).strip()
    blocks = SQL_BLOCK_RE.findall(s)
    if blocks:
        # берём последний блок, в нём обычно итоговый запрос
        s = blocks[-1].strip()
    # убрать ведущие пометки
    s = re.sub(r"^(?:sql|sqlite|запрос|query)\s*[:\-]\s*", "", s.strip(), flags=re.IGNORECASE)
    s = s.strip().strip("`").strip()
    # если после SQL идёт текст — оставим часть до первой точки с запятой
    if ";" in s:
        s = s.split(";")[0].strip()
    return s.strip()


def normalize_sql(sql):
    s = (sql or "").strip().lower()
    s = re.sub(r"\s+", " ", s)
    s = s.rstrip(";").strip()
    return s


def run_sql(db_path, sql, timeout=8.0):
    """Выполняет SQL в read-only SQLite с ограничением по времени."""
    if not sql or not sql.strip():
        return {"ok": False, "rows": None, "error": "empty sql"}
    uri = "file:" + db_path.replace("\\", "/") + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=5)
    except Exception as e:
        return {"ok": False, "rows": None, "error": f"connect: {e}"}
    t0 = time.time()
    try:
        conn.set_progress_handler(lambda: 1 if time.time() - t0 > timeout else 0, 50000)
        cur = conn.execute(sql)
        rows = cur.fetchall()
        return {"ok": True, "rows": rows, "error": None}
    except Exception as e:
        return {"ok": False, "rows": None, "error": f"{type(e).__name__}: {e}"}
    finally:
        try:
            conn.close()
        except Exception:
            pass


def results_equal(gold_rows, pred_rows, ordered=False):
    if gold_rows is None or pred_rows is None:
        return False
    if len(gold_rows) != len(pred_rows):
        return False
    if ordered:
        return [tuple(r) for r in gold_rows] == [tuple(r) for r in pred_rows]
    return Counter(tuple(r) for r in gold_rows) == Counter(tuple(r) for r in pred_rows)


def is_ordered_query(gold_sql):
    # ORDER BY на верхнем уровне: для наших запросов достаточно проверить наличие
    return bool(re.search(r"\border\s+by\b", gold_sql, re.IGNORECASE))


def evaluate_records(records, predictions, db_dir=DEFAULT_DB_DIR, timeout=8.0):
    """records: список dict с id/db_id/question/sql/difficulty; predictions: {id: raw_text}."""
    per = []
    for rec in records:
        rid = rec["id"]
        db_path = os.path.join(db_dir, rec["db_id"] + ".sqlite")
        gold = run_sql(db_path, rec["sql"], timeout)
        raw = predictions.get(rid, "")
        pred_sql = extract_sql(raw)
        pred = run_sql(db_path, pred_sql, timeout) if pred_sql else {"ok": False, "rows": None, "error": "no sql"}
        ordered = is_ordered_query(rec["sql"])
        matched = bool(gold["ok"] and pred["ok"] and results_equal(gold["rows"], pred["rows"], ordered=ordered))
        per.append({
            "id": rid, "db_id": rec["db_id"], "difficulty": rec.get("difficulty"),
            "question": rec["question"], "gold_sql": rec["sql"],
            "raw_output": raw, "pred_sql": pred_sql,
            "gold_ok": gold["ok"], "gold_error": gold["error"],
            "gold_rows": len(gold["rows"]) if gold["ok"] else None,
            "valid_sql": bool(pred["ok"]), "error": pred["error"],
            "pred_rows": len(pred["rows"]) if pred["ok"] else None,
            "ordered": ordered, "match": matched,
            "exact_match": normalize_sql(pred_sql) == normalize_sql(rec["sql"]),
        })
    return per


def bootstrap_ci(flags, n_boot=2000, seed=42):
    n = len(flags)
    if n == 0:
        return [0.0, 0.0]
    rng = random.Random(seed)
    means = []
    for _ in range(n_boot):
        s = sum(flags[rng.randrange(n)] for _ in range(n))
        means.append(s / n)
    means.sort()
    return [means[int(0.025 * n_boot)], means[int(0.975 * n_boot)]]


def aggregate(per):
    n = len(per)
    if n == 0:
        return {}
    flags = [1 if x["match"] else 0 for x in per]
    acc = sum(flags) / n
    out = {
        "n": n,
        "execution_accuracy": round(acc, 4),
        "execution_accuracy_ci95": [round(x, 4) for x in bootstrap_ci(flags)],
        "valid_sql_rate": round(sum(1 for x in per if x["valid_sql"]) / n, 4),
        "exact_match": round(sum(1 for x in per if x["exact_match"]) / n, 4),
        "by_db": {},
        "by_difficulty": {},
        "by_ordered": {},
    }
    for key, out_key in (("db_id", "by_db"), ("difficulty", "by_difficulty"), ("ordered", "by_ordered")):
        groups = {}
        for x in per:
            groups.setdefault(str(x.get(key)), []).append(1 if x["match"] else 0)
        out[out_key] = {
            k: {"n": len(v), "acc": round(sum(v) / len(v), 4)} for k, v in sorted(groups.items())
        }
    return out

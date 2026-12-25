"""Разбор ошибок по per_example-файлам из results/.

Пример:
  python src/analyze_errors.py --results-dir results --split test
"""
import argparse
import json
import os
import re
import sys
from collections import Counter

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

METHODS = ["rut5_base", "zero_shot", "few_shot", "sc", "repair"]
DISPLAY = {
    "rut5_base": "ruT5-base, файнтюн",
    "zero_shot": "Qwen zero-shot",
    "few_shot": "Qwen 3-shot",
    "sc": "Qwen 3-shot + self-consistency",
    "repair": "Qwen 3-shot + repair",
}


def error_bucket(err):
    e = (err or "").lower()
    if not e or e == "no sql":
        return "пустой ответ"
    if "no such column" in e:
        return "нет такой колонки"
    if "no such table" in e:
        return "нет такой таблицы"
    if "syntax error" in e or "incomplete input" in e:
        return "синтаксис"
    if "wrong number of arguments" in e:
        return "неверное число аргументов"
    if "ambiguous column" in e:
        return "неоднозначная колонка"
    if "interrupted" in e:
        return "таймаут"
    if "only one statement" in e:
        return "несколько SQL-запросов"
    return "другое"


def load_per(path):
    out = []
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            if line.strip():
                out.append(json.loads(line))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results-dir", default=os.path.join(ROOT, "results"))
    ap.add_argument("--split", default="test")
    args = ap.parse_args()

    per = {}
    for m in METHODS:
        p = os.path.join(args.results_dir, f"{m}_{args.split}.per_example.jsonl")
        d = load_per(p)
        if d:
            per[m] = d

    lines = [f"# Разбор ошибок ({args.split})\n"]
    lines.append("| Метод | n | correct | invalid SQL | valid, но неверный результат |")
    lines.append("|---|---|---|---|---|")
    for m, d in per.items():
        n = len(d)
        corr = sum(1 for x in d if x["match"])
        inval = sum(1 for x in d if not x["valid_sql"])
        wrong = n - corr - inval
        lines.append(f"| {DISPLAY.get(m, m)} | {n} | {corr} | {inval} | {wrong} |")
    lines.append("")

    lines.append("## Невалидный SQL по типам ошибок\n")
    for m, d in per.items():
        inval = [x for x in d if not x["valid_sql"]]
        if not inval:
            continue
        c = Counter(error_bucket(x.get("error")) for x in inval)
        lines.append(f"- **{DISPLAY.get(m, m)}**: " + ", ".join(f"{k} — {v}" for k, v in c.most_common()))
    lines.append("")

    # парные сравнения
    def pair(a, b):
        if a not in per or b not in per:
            return
        da = {x["id"]: x for x in per[a]}
        db = {x["id"]: x for x in per[b]}
        common = sorted(set(da) & set(db))
        both = sum(1 for i in common if da[i]["match"] and db[i]["match"])
        only_a = sum(1 for i in common if da[i]["match"] and not db[i]["match"])
        only_b = sum(1 for i in common if not da[i]["match"] and db[i]["match"])
        neither = len(common) - both - only_a - only_b
        lines.append(f"- **{DISPLAY.get(a, a)} vs {DISPLAY.get(b, b)}**: оба верны — {both}, "
                     f"только первый — {only_a}, только второй — {only_b}, оба ошиблись — {neither}")

    lines.append("## Парные сравнения\n")
    pair("few_shot", "sc")
    pair("few_shot", "repair")
    pair("zero_shot", "few_shot")
    pair("rut5_base", "zero_shot")
    lines.append("")

    lines.append("## Примеры ошибок (по методу)\n")
    for m, d in per.items():
        bad = [x for x in d if not x["match"]]
        lines.append(f"### {DISPLAY.get(m, m)} — {len(bad)} ошибок\n")
        for x in bad[:12]:
            err = x.get("error") or "результат не совпал"
            lines.append(f"- `{x['id']}` ({x['difficulty']}): {x['question']}")
            lines.append(f"  - pred: `{x['pred_sql'][:200]}`")
            lines.append(f"  - {str(err)[:200]}")
        lines.append("")

    text = "\n".join(lines)
    out = os.path.join(args.results_dir, "error_analysis.md")
    open(out, "w", encoding="utf-8").write(text)
    print(text[:4000])
    print("\nwritten", out)


if __name__ == "__main__":
    main()

"""Собирает сводную таблицу по metrics-файлам из results/."""
import argparse
import glob
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ORDER = ["rut5_base", "zero_shot", "few_shot", "sc", "repair"]
DISPLAY = {
    "rut5_base": "ruT5-base, файнтюн",
    "zero_shot": "Qwen2.5-Coder-7B, zero-shot",
    "few_shot": "Qwen2.5-Coder-7B, 3-shot",
    "sc": "Qwen2.5-Coder-7B, 3-shot + self-consistency (n=3)",
    "repair": "Qwen2.5-Coder-7B, 3-shot + repair",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results-dir", default=os.path.join(ROOT, "results"))
    ap.add_argument("--split", default="test")
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "summary.md"))
    args = ap.parse_args()

    files = glob.glob(os.path.join(args.results_dir, f"*_{args.split}.metrics.json"))
    data = {}
    for p in files:
        name = os.path.basename(p)[: -len(f"_{args.split}.metrics.json")]
        if name.startswith("_") or name == "oracle":
            continue
        data[name] = json.load(open(p, encoding="utf-8"))
    names = [n for n in ORDER if n in data] + sorted(n for n in data if n not in ORDER)

    lines = []
    lines.append(f"# Результаты на {args.split} (execution accuracy)\n")
    lines.append("| Метод | n | EA | 95% CI | Valid SQL | EM | easy | medium | hard |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for n in names:
        d = data[n]
        ci = d.get("execution_accuracy_ci95", [0, 0])
        bd = d.get("by_difficulty", {})
        lines.append(
            f"| {DISPLAY.get(n, n)} | {d['n']} | {d['execution_accuracy']:.3f} | "
            f"[{ci[0]:.3f}, {ci[1]:.3f}] | {d['valid_sql_rate']:.3f} | {d['exact_match']:.3f} | "
            f"{bd.get('easy', {}).get('acc', float('nan')):.3f} | "
            f"{bd.get('medium', {}).get('acc', float('nan')):.3f} | "
            f"{bd.get('hard', {}).get('acc', float('nan')):.3f} |"
        )
    lines.append("")
    lines.append("## По базам\n")
    dbs = sorted({k for d in data.values() for k in d.get("by_db", {})})
    lines.append("| Метод | " + " | ".join(dbs) + " |")
    lines.append("|---|" + "---|" * len(dbs))
    for n in names:
        d = data[n]
        cells = []
        for db in dbs:
            v = d.get("by_db", {}).get(db, {})
            cells.append(f"{v.get('acc', float('nan')):.3f} (n={v.get('n', 0)})")
        lines.append(f"| {DISPLAY.get(n, n)} | " + " | ".join(cells) + " |")
    lines.append("")

    if names:
        best = max(names, key=lambda n: data[n]["execution_accuracy"])
        lines.append(f"Лучший результат: **{DISPLAY.get(best, best)}** — EA {data[best]['execution_accuracy']:.3f}.")
        lines.append("")

    text = "\n".join(lines)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    open(args.out, "w", encoding="utf-8").write(text)
    print(text)


if __name__ == "__main__":
    main()

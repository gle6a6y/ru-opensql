import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "notebooks", "colab_run.ipynb")
os.makedirs(os.path.dirname(OUT), exist_ok=True)

cells = []


def md(src):
    cells.append({"cell_type": "markdown", "metadata": {}, "source": src.splitlines(keepends=True)})


def code(src):
    cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
                  "source": src.splitlines(keepends=True)})


md("""# RuOpenSQL — эксперименты на Colab

Ноутбук для запуска бейзлайнов на GPU. Порядок: сверху вниз, каждый блок — отдельная ячейка.

- Нужен Colab с GPU (T4 подойдёт).
- Модели: Qwen2.5-Coder-7B-Instruct (4-bit) и ruT5-base.
- Все результаты пишутся в `results/`. Ячейки можно перезапускать: уже готовые примеры не пересчитываются.
- Последняя ячейка скачает `ru_opensql_results.zip` — пришли его в чат.
- Если ячейка упала, скопируй текст ошибки в чат.
""")

code("""REPO_URL = "https://github.com/gle6a6y/ru-opensql.git"
REPO_DIR = "/content/ru-opensql"

import os, subprocess, sys

if not os.path.isdir(REPO_DIR):
    subprocess.run(["git", "clone", REPO_URL, REPO_DIR], check=True)
else:
    subprocess.run(["git", "-C", REPO_DIR, "pull", "--ff-only"], check=False)
os.chdir(REPO_DIR)
print("cwd:", os.getcwd())

!nvidia-smi
!python --version
""")

code("""!pip -q install -U transformers accelerate bitsandbytes sentencepiece protobuf
import torch, transformers, sentencepiece, google.protobuf
print("torch", torch.__version__, "cuda:", torch.cuda.is_available(), "transformers", transformers.__version__)
print("protobuf", google.protobuf.__version__, "sentencepiece", sentencepiece.__version__)
if not torch.cuda.is_available():
    raise RuntimeError("GPU не подключён. Runtime -> Change runtime type -> T4 GPU, сохрани и перезапусти среду.")
""")

md("""## 1. ruT5-base (классический baseline, файнтюн на train)

~2–5 минут на T4. Вход — список таблиц и вопрос, выход — SQL.
""")

code("""!python src/run_rut5.py --split test --epochs 6
!python src/evaluate.py --split test --predictions results/rut5_base_test.jsonl --out-prefix results/rut5_base_test
""")

md("""## 2. Qwen2.5-Coder-7B-Instruct, zero-shot

Модель скачается (~15 ГБ), загрузка займёт несколько минут. Дальше — ~65 запросов.
""")

code("""!python src/run_baselines.py --split test --methods zero_shot
!python src/evaluate.py --split test --predictions results/zero_shot_test.jsonl --out-prefix results/zero_shot_test
""")

md("""## 3. Qwen, few-shot (3 похожих примера из train)

""")

code("""!python src/run_baselines.py --split test --methods few_shot
!python src/evaluate.py --split test --predictions results/few_shot_test.jsonl --out-prefix results/few_shot_test
""")

md("""## 4. Наш подход: few-shot + self-consistency (3 сэмпла, голосование по результату)

""")

code("""!python src/run_baselines.py --split test --methods sc
!python src/evaluate.py --split test --predictions results/sc_test.jsonl --out-prefix results/sc_test
""")

md("""## 5. Наш подход: few-shot + repair по ошибке/пустому результату

""")

code("""!python src/run_baselines.py --split test --methods repair
!python src/evaluate.py --split test --predictions results/repair_test.jsonl --out-prefix results/repair_test
""")

md("""## 6. Сводная таблица и скачивание результатов

""")

code("""!python src/summarize_results.py --results-dir results --split test --out results/summary.md
print(open("results/summary.md", encoding="utf-8").read())

!zip -qr /content/ru_opensql_results.zip results
from google.colab import files
files.download("/content/ru_opensql_results.zip")
""")

nb = {
    "cells": cells,
    "metadata": {
        "colab": {"provenance": []},
        "kernelspec": {"display_name": "Python 3", "name": "python3"},
        "language_info": {"name": "python"},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(nb, f, ensure_ascii=False, indent=1)
print("written", OUT)

# RuOpenSQL — русскоязычный text-to-SQL по открытым данным Москвы

Учебный проект по курсу NLP (Autumn 2026). Небольшой бенчмарк: вопрос на русском языке → SQL-запрос к реальной SQLite-базе, собранной из открытых данных [data.mos.ru](https://data.mos.ru).

Репозиторий: https://github.com/gle6a6y/ru-opensql · [Ноутбук для Colab](https://colab.research.google.com/github/gle6a6y/ru-opensql/blob/main/notebooks/colab_run.ipynb)

- **255 пар** «вопрос → SQL» в 4 базах (11 таблиц): наземный транспорт, метро, пассажиропоток, тарифы.
- Сплиты: **train 140 / dev 50 / test 65**. Тест не использовался при составлении промптов и обучении.
- Сложность: easy 142, medium 90, hard 23 (эвристика по SQL-фичам, см. `src/build_dataset.py`).
- Бейзлайны: ruT5-base (файнтюн), Qwen2.5-Coder-7B-Instruct (zero-shot, few-shot, self-consistency, repair).
- Отчёт: [`report/report.pdf`](report/report.pdf) (English, LaTeX-исходник: [`report/main.tex`](report/main.tex), библиография: [`report/lit.bib`](report/lit.bib)). Датасет: [`data/DATASET_CARD.md`](data/DATASET_CARD.md).

## Данные

| База | Тема | Таблиц | Строк | Вопросов |
|---|---|---|---|---|
| `ngpt` | наземный городской транспорт: маршруты, остановки, рейсы, календарь, предприятия | 5 | 179 355 | 81 |
| `metro` | линии метро и квартальный пассажиропоток станций | 2 | 6 775 | 60 |
| `ridership` | помесячный пассажиропоток по видам транспорта | 1 | 514 | 53 |
| `tariffs` | тарифы, зоны действия, перевозчики | 3 | 586 | 61 |

Источник — 9 наборов data.mos.ru (реестры маршрутов/остановок/рейсов, пассажиропоток, линии и станции метро, тарифы). ID наборов, номера релизов и даты выгрузки лежат в `data/meta/*.json` и в [DATASET_CARD.md](data/DATASET_CARD.md). Сырые JSON сохраняются в `data/raw/` скриптом `src/fetch_mos.py` (в репозиторий не коммитятся из-за размера).

## Структура

```
data/
  raw/                сырые выгрузки data.mos.ru (скачиваются скриптом)
  meta/               карточки наборов data.mos.ru
  databases/          4 SQLite-базы (*.sqlite)
  questions/          исходные пары вопрос→SQL по базам
  dataset.jsonl       весь датасет с id, фичами SQL, сложностью, сплитом
  train/dev/test.jsonl
  schema_prompts.json описания схем на русском для промптов
  schema_ddl.json     DDL таблиц
  stats.json          статистика датасета
src/
  fetch_mos.py        скачивание наборов с data.mos.ru API v2
  build_dbs.py        сборка SQLite-баз из сырых JSON
  build_dataset.py    id, фичи, сложность, сплиты, schema-промпты
  eval_utils.py       извлечение SQL, исполнение, сравнение результатов, метрики
  evaluate.py         оценка предсказаний (execution accuracy и т.д.)
  run_baselines.py    Qwen2.5-Coder: zero-shot / few-shot / self-consistency / repair
  run_rut5.py         ruT5-base: файнтюн на train
  summarize_results.py сводная таблица по results/
  dataset_stats.py    статистика для отчёта
  make_notebook.py    генератор notebooks/colab_run.ipynb
notebooks/
  colab_run.ipynb     всё для запуска экспериментов на Colab (T4)
results/              предсказания и метрики после прогона
report/               report.pdf и исходник
```

## Воспроизведение

```bash
python src/fetch_mos.py      # скачать сырые JSON (data.mos.ru API v2, без ключа)
python src/build_dbs.py      # собрать 4 SQLite-базы
python src/build_dataset.py  # собрать датасет, сплиты, schema-промпты
python src/validate_dataset.py  # проверить, что все gold SQL исполняются
python src/evaluate.py --split test --predictions results/zero_shot_test.jsonl \
    --out-prefix results/zero_shot_test
```

Эксперименты на GPU: открыть `notebooks/colab_run.ipynb` в Colab (T4), выполнять ячейки сверху вниз. Ноутбук сам клонирует репозиторий, ставит зависимости, гоняет ruT5 и Qwen, считает метрики и в конце скачивает `ru_opensql_results.zip`. Ячейки перезапускаемые: уже посчитанные id пропускаются.

## Метрика

Основная — **execution accuracy (EA)**: предсказанный SQL исполняется на той же базе, результат сравнивается с эталонным. Сравнение — как мультимножество строк; порядок строк учитывается, только если в эталонном запросе есть `ORDER BY`. Дополнительно: valid SQL rate, exact match по нормализованному SQL, разбивка по базам и сложности, bootstrap 95% CI (`eval_utils.py`).

## Результаты (test, n = 65)

Лучший результат — Qwen2.5-Coder-7B-Instruct, 3-shot + repair: EA 0.892 [0.815, 0.954]. Полная таблица — [results/summary.md](results/summary.md), разбор ошибок — [results/error_analysis.md](results/error_analysis.md).

| Метод | EA | 95% CI |
|---|---|---|
| ruT5-base, файнтюн | 0.061 | [0.015, 0.123] |
| Qwen2.5-Coder-7B, zero-shot | 0.723 | [0.615, 0.831] |
| Qwen2.5-Coder-7B, 3-shot | 0.877 | [0.785, 0.954] |
| Qwen2.5-Coder-7B, 3-shot + self-consistency (n=3) | 0.862 | [0.769, 0.939] |
| Qwen2.5-Coder-7B, 3-shot + repair | 0.892 | [0.815, 0.954] |

Разница между 3-shot и repair — один вопрос (тест МакНемара p = 1.0), так что это шум. Прогон: Colab Tesla T4, Python 3.13, torch 2.14.1+cu130, transformers 5.27.1; Qwen2.5-Coder-7B-Instruct в 4-bit, greedy; для self-consistency — temperature 0.7, 3 сэмпла. Сырые ответы, метрики и per-example разбор лежат в `results/`.

## Ограничения

- Датасет маленький (255 вопросов), сплит случайный стратифицированный, а не по базам; это in-distribution оценка.
- Сложность — эвристика по SQL, а не разметка людьми.
- Вопросы и эталонные SQL подготовлены с помощью языковой модели и автоматически проверены исполнением (255/255 исполняются, дубликатов нет); независимая ручная разметка не проводилась.
- Русские text-to-SQL бенчмарки уже существуют: PAUQ (перевод/локализация Spider) и RedSQL (9 доменных баз). Наш датасет отличается доменом — реальные открытые данные Москвы, оригинальные русские вопросы, воспроизводимая сборка из API.
- Модели сравниваются только на открытых моделях, без проприетарных API.

## Ссылки

- [PAUQ: Text-to-SQL in Russian](https://aclanthology.org/2022.findings-emnlp.175/) (Bakshandaeva et al., Findings of EMNLP 2022)
- [RedSQL: Russian Domain-Specific Text-to-SQL Benchmark](https://aclanthology.org/2025.bsnlp-1.9/) (BSNLP 2025)
- [Spider](https://yale-lily.github.io/spider), [BIRD](https://bird-bench.github.io/)
- [data.mos.ru](https://data.mos.ru) — открытые данные Москвы

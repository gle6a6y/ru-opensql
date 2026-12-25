Здесь появятся результаты прогона на Colab:

- `<method>_test.jsonl` — сырые ответы модели (`id`, `raw_output`, ...);
- `<method>_test.metrics.json` — агрегированные метрики;
- `<method>_test.per_example.jsonl` — разбор по каждому вопросу;
- `summary.md` — сводная таблица;
- `error_analysis.md` — разбор ошибок.

Методы: `rut5_base`, `zero_shot`, `few_shot`, `sc`, `repair`.

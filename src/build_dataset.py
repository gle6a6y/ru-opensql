"""Собирает финальный датасет: id, фичи SQL, сложность, сплиты, schema-промпты.

Вход:  data/questions/*.jsonl
Выход: data/dataset.jsonl, data/train.jsonl, data/dev.jsonl, data/test.jsonl,
       data/schema_prompts.json
"""
import json
import os
import random
import re
import sqlite3
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QDIR = os.path.join(ROOT, "data", "questions")
DATA = os.path.join(ROOT, "data")
DBS = os.path.join(DATA, "databases")

SCHEMA_PROMPTS = {
"ngpt": """База данных: ngpt — наземный городской пассажирский транспорт Москвы (SQLite).

Таблица agencies — транспортные предприятия:
  agency_code INTEGER PRIMARY KEY — код предприятия
  agency_name TEXT — название перевозчика
  agency_url TEXT NULL — сайт (может быть NULL)
  agency_timezone TEXT — часовой пояс

Таблица routes — маршруты:
  route_id INTEGER PRIMARY KEY — код маршрута
  agency_code INTEGER — код перевозчика (agencies.agency_code)
  route_short_name TEXT — краткое имя/номер маршрута (например, '466', 'Т1', 'м56', 'е50')
  route_long_name TEXT — полное название маршрута (конечные остановки)
  route_type INTEGER — вид транспорта: 0 = трамвай, 3 = автобус, 5 = прочее

Таблица stops — остановки:
  stop_id INTEGER PRIMARY KEY — код остановки
  stop_name TEXT — название остановки
  transport_type TEXT — вид(ы) транспорта: 'Автобус', 'Трамвай', 'Троллейбус' или несколько через запятую
  has_pavilion INTEGER — 1 если есть павильон, иначе 0
  electrification TEXT — 'Подключен', 'Подключение запланировано' или 'Подключение не предусмотрено'
  operator_name TEXT NULL — оператор (NULL, если не указан)
  latitude REAL — широта
  longitude REAL — долгота

Таблица calendar — календарь сервисов:
  service_id INTEGER PRIMARY KEY — код сервиса
  monday, tuesday, wednesday, thursday, friday, saturday, sunday INTEGER — 1 если сервис работает в этот день недели, иначе 0
  start_date TEXT — дата начала, формат YYYY-MM-DD
  end_date TEXT — дата окончания, формат YYYY-MM-DD

Таблица trips — рейсы:
  trip_id TEXT PRIMARY KEY — идентификатор рейса
  route_id INTEGER — маршрут (routes.route_id)
  service_id INTEGER — календарный сервис (calendar.service_id)
  direction_id INTEGER — направление, 0 или 1

Размеры таблиц: agencies 5, routes 959, stops 17905, calendar 1876, trips 148610 строк.
Рейсы в trips есть не у всех маршрутов (у 713 из 959).""",

"metro": """База данных: metro — Московский метрополитен: линии и пассажиропоток станций (SQLite).

Таблица lines — линии метро:
  line TEXT PRIMARY KEY — название линии
  stations_count INTEGER NULL — число станций
  length_km REAL NULL — протяжённость, км
  carriages_count INTEGER NULL — число вагонов
  Всего 19 линий; у Каховской линии, монорельса и Рублёво-Архангельской линии числовые поля NULL.

Таблица station_flow — пассажиропоток по станциям по кварталам:
  id INTEGER PRIMARY KEY
  station_name TEXT — название станции
  line TEXT — линия (lines.line)
  year INTEGER — год (2021–2026)
  quarter INTEGER — номер квартала (1–4, где 1 = I квартал)
  incoming_passengers INTEGER — вошло пассажиров за квартал
  outgoing_passengers INTEGER — вышло пассажиров за квартал
  Всего 6756 записей. 2026 год неполный: только кварталы 1–3. Одноимённые станции могут быть на разных линиях.""",

"ridership": """База данных: ridership — пассажиропоток по видам транспорта Москвы (SQLite).

Таблица monthly — помесячные перевозки:
  id INTEGER PRIMARY KEY
  year INTEGER — год, 2019–2026
  month INTEGER — номер месяца, 1–12
  month_name TEXT — название месяца по-русски ('Январь', 'Февраль', ...)
  transport_type TEXT — 'Автобус', 'Трамвай', 'Троллейбус', 'Электробус', 'Московский метрополитен', 'Московское центральное кольцо'
  passengers INTEGER — число перевезённых пассажиров за месяц
  Всего 514 записей. За 2026 год есть только январь–ноябрь. Троллейбус встречается только до 2022 года.""",

"tariffs": """База данных: tariffs — тарифы на проезд в городском транспорте Москвы (SQLite).

Таблица tariffs — тарифы:
  id INTEGER PRIMARY KEY
  tariff_name TEXT — название тарифа (одно и то же название может встречаться несколько раз для разных зон/видов транспорта)
  ticket_cost INTEGER — стоимость в рублях
  transport_type TEXT — на какие виды транспорта/зоны действует (текст)
  ticket_validity TEXT — срок действия (текст)
  number_of_zones INTEGER NULL — число зон (NULL, если не указано)
  tariff_distance TEXT NULL — тарифное расстояние (текст, NULL если не указано)

Таблица tariff_zones — зоны действия тарифа:
  tariff_id INTEGER — код тарифа (tariffs.id)
  zone TEXT — зона действия ('Зона А', 'Зона Б', 'МЦК', 'МЦД', 'Москва МО' и т.д.)

Таблица tariff_carriers — перевозчики тарифа:
  tariff_id INTEGER — код тарифа (tariffs.id)
  carrier TEXT — перевозчик

Всего в tariffs 135 строк, 51 различное название; в tariff_zones 195 строк, в tariff_carriers 256 строк.""",
}

TABLE_NAMES = {
    "ngpt": ["agencies", "routes", "stops", "calendar", "trips"],
    "metro": ["lines", "station_flow"],
    "ridership": ["monthly"],
    "tariffs": ["tariffs", "tariff_zones", "tariff_carriers"],
}


def sql_features(sql):
    low = sql.lower()
    feat = {
        "joins": len(re.findall(r"\bjoin\b", low)),
        "tables": len(set(re.findall(r"\b(?:from|join)\s+([a-z_]+)", low))),
        "subqueries": low.count("(select"),
        "has_cte": "with " in low,
        "has_window": " over(" in low or " over (" in low,
        "has_group_by": "group by" in low,
        "has_having": "having" in low,
        "has_order_by": "order by" in low,
        "has_limit": "limit" in low,
        "has_distinct": "distinct" in low,
        "has_like": " like " in low,
        "has_not_exists": "not exists" in low,
        "has_case": "case when" in low,
        "aggregation": bool(re.search(r"\b(count|sum|avg|min|max|round|total)\s*\(", low)),
    }
    return feat


def difficulty_of(feat):
    score = 0
    score += 2 * feat["joins"]
    score += feat["subqueries"]
    score += 2 if feat["has_cte"] else 0
    score += 2 if feat["has_window"] else 0
    score += 1 if feat["has_group_by"] else 0
    score += 1 if feat["has_having"] else 0
    score += 1 if feat["has_distinct"] else 0
    score += 1 if feat["has_not_exists"] else 0
    score += 1 if feat["has_case"] else 0
    # COUNT(*) без группировки/джойнов — всё ещё простое
    if feat["aggregation"] and feat["has_group_by"]:
        score += 1
    if score >= 4:
        return "hard"
    if score >= 1:
        return "medium"
    return "easy"


def assign_splits(items, seed=42, frac_test=0.25, frac_dev=0.2):
    rng = random.Random(seed)
    groups = {}
    for it in items:
        groups.setdefault((it["db_id"], it["difficulty"]), []).append(it)
    for key in sorted(groups):
        g = groups[key]
        rng.shuffle(g)
        n = len(g)
        n_test = int(round(frac_test * n))
        n_dev = int(round(frac_dev * n))
        if n >= 2:
            n_test = max(1, n_test)
        if n >= 3:
            n_dev = max(1, n_dev)
        n_train = n - n_test - n_dev
        if n_train < 0:
            n_train = 0
        for i, it in enumerate(g):
            if i < n_train:
                it["split"] = "train"
            elif i < n_train + n_dev:
                it["split"] = "dev"
            else:
                it["split"] = "test"


def main():
    items = []
    for db in ["ngpt", "metro", "ridership", "tariffs"]:
        path = os.path.join(QDIR, f"{db}.jsonl")
        for i, line in enumerate(open(path, encoding="utf-8"), 1):
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            obj["db_id"] = db
            obj["id"] = f"{db}_{i:03d}"
            feat = sql_features(obj["sql"])
            obj["features"] = feat
            obj["difficulty"] = difficulty_of(feat)
            items.append(obj)
    assign_splits(items)

    for split in ["train", "dev", "test"]:
        sub = [x for x in items if x["split"] == split]
        with open(os.path.join(DATA, f"{split}.jsonl"), "w", encoding="utf-8") as f:
            for x in sub:
                f.write(json.dumps({"id": x["id"], "db_id": x["db_id"], "question": x["question"],
                                    "sql": x["sql"], "difficulty": x["difficulty"]},
                                   ensure_ascii=False) + "\n")
    with open(os.path.join(DATA, "dataset.jsonl"), "w", encoding="utf-8") as f:
        for x in items:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
    with open(os.path.join(DATA, "schema_prompts.json"), "w", encoding="utf-8") as f:
        json.dump(SCHEMA_PROMPTS, f, ensure_ascii=False, indent=1)

    # DDL из sqlite_master (для отчёта/приложения)
    ddls = {}
    for db in TABLE_NAMES:
        conn = sqlite3.connect(os.path.join(DBS, db + ".sqlite"))
        rows = conn.execute("SELECT name, sql FROM sqlite_master WHERE type IN ('table','index') ORDER BY type DESC, name").fetchall()
        ddls[db] = [r[1] for r in rows if r[1]]
        conn.close()
    with open(os.path.join(DATA, "schema_ddl.json"), "w", encoding="utf-8") as f:
        json.dump(ddls, f, ensure_ascii=False, indent=1)

    from collections import Counter
    print("total:", len(items))
    print("by db:", Counter(x["db_id"] for x in items))
    print("by difficulty:", Counter(x["difficulty"] for x in items))
    print("by split:", Counter(x["split"] for x in items))
    for split in ["train", "dev", "test"]:
        print(split, Counter((x["db_id"], x["difficulty"]) for x in items if x["split"] == split))
    print("--- difficulty by db ---")
    for db in ["ngpt", "metro", "ridership", "tariffs"]:
        print(db, Counter(x["difficulty"] for x in items if x["db_id"] == db))


if __name__ == "__main__":
    main()

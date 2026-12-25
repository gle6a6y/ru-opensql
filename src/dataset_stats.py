import json, os, sqlite3, sys
from collections import Counter
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, 'data')

items = [json.loads(l) for l in open(os.path.join(D, 'dataset.jsonl'), encoding='utf-8')]
stats = {'total': len(items), 'by_split': dict(Counter(x['split'] for x in items)),
         'by_db': dict(Counter(x['db_id'] for x in items)),
         'by_difficulty': dict(Counter(x['difficulty'] for x in items)), 'databases': {}}
for db in ['ngpt', 'metro', 'ridership', 'tariffs']:
    conn = sqlite3.connect(os.path.join(D, 'databases', db + '.sqlite'))
    tables = {}
    for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
        tables[t] = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    conn.close()
    sub = [x for x in items if x['db_id'] == db]
    stats['databases'][db] = {
        'n_questions': len(sub), 'n_tables': len(tables), 'rows': tables,
        'by_split': dict(Counter(x['split'] for x in sub)),
        'by_difficulty': dict(Counter(x['difficulty'] for x in sub)),
    }

feat_names = ['joins', 'subqueries', 'has_cte', 'has_window', 'has_group_by', 'has_having', 'has_order_by',
              'has_limit', 'has_distinct', 'has_like', 'has_not_exists', 'has_case', 'aggregation']
stats['features'] = {f: sum(1 for x in items if x['features'].get(f)) for f in feat_names}
stats['any_join'] = sum(1 for x in items if x['features']['joins'] > 0)
stats['any_subquery'] = sum(1 for x in items if x['features']['subqueries'] > 0)
stats['avg_question_words'] = round(sum(len(x['question'].split()) for x in items) / len(items), 1)
stats['avg_sql_chars'] = round(sum(len(x['sql']) for x in items) / len(items), 1)

# таблица размеров
print(json.dumps(stats, ensure_ascii=False, indent=1))
json.dump(stats, open(os.path.join(D, 'stats.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

# markdown для отчёта
lines = []
for db in ['ngpt', 'metro', 'ridership', 'tariffs']:
    s = stats['databases'][db]
    lines.append(f"| {db} | {s['n_questions']} | {s['n_tables']} | {s['by_split'].get('train',0)} / {s['by_split'].get('dev',0)} / {s['by_split'].get('test',0)} |")
print('\n'.join(lines))

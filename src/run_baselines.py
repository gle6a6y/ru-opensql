"""Бейзлайны с открытой кодовой LLM (Qwen2.5-Coder) на GPU.

Запуск в Colab:
  python src/run_baselines.py --methods zero_shot few_shot sc repair --split test

Методы:
  zero_shot — схема + вопрос → SQL
  few_shot  — + 3 похожих примера из train (TF-IDF по символьным n-граммам, только та же БД)
  sc        — few-shot + self-consistency: 3 сэмпла, голосование по результату выполнения
  repair    — few-shot + один ремонт запроса по тексту ошибки/пустому результату
  cot       — few-shot + «сначала план, потом SQL» (опционально)
"""
import argparse
import json
import os
import random
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from eval_utils import extract_sql, load_jsonl, run_sql, save_jsonl  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMAS = json.load(open(os.path.join(ROOT, "data", "schema_prompts.json"), encoding="utf-8"))

SYSTEM_PROMPT = (
    "Ты — SQL-ассистент. По схеме базы данных SQLite и вопросу пользователя на русском языке "
    "составь один корректный SQL-запрос. Используй только таблицы и столбцы из схемы. "
    "Не пиши пояснений, верни только SQL в блоке ```sql ...```."
)


class FewShotRetriever:
    """TF-IDF по символьным n-граммам (2–4), косинусная близость, только примеры той же БД.

    Реализовано на чистом Python, чтобы не тащить sklearn в Colab.
    """

    def __init__(self, train, k=3):
        import math
        from collections import Counter

        self.k = k
        self.math = math
        self.Counter = Counter
        self.by_db = {}
        for db in sorted({e["db_id"] for e in train}):
            exs = [e for e in train if e["db_id"] == db]
            dfs = Counter()
            tfs = []
            for e in exs:
                tf = Counter(self._grams(e["question"]))
                tfs.append(tf)
                for g in tf:
                    dfs[g] += 1
            idf = {g: math.log((len(exs) + 1) / (c + 1)) + 1.0 for g, c in dfs.items()}
            docs = []
            for tf in tfs:
                weights = {g: (1.0 + math.log(c)) * idf[g] for g, c in tf.items()}
                norm = math.sqrt(sum(v * v for v in weights.values())) or 1.0
                docs.append({g: v / norm for g, v in weights.items()})
            self.by_db[db] = (exs, docs, idf)

    @staticmethod
    def _grams(text):
        s = " " + text.lower().replace("ё", "е") + " "
        words = re.findall(r"[а-яa-z0-9]+", s)
        out = []
        for w in words:
            out.extend([w, w])  # вес словам: чтобы «маршрутов» матчился с «маршрутов»
        for n in (2, 3, 4):
            out.extend(s[i:i + n] for i in range(len(s) - n + 1))
        return out

    def _query_vec(self, text, idf):
        from collections import Counter
        import math

        tf = Counter(self._grams(text))
        weights = {g: (1.0 + math.log(c)) * idf[g] for g, c in tf.items() if g in idf}
        norm = math.sqrt(sum(v * v for v in weights.values())) or 1.0
        return {g: v / norm for g, v in weights.items()}

    def get(self, rec):
        exs, docs, idf = self.by_db[rec["db_id"]]
        qv = self._query_vec(rec["question"], idf)
        scores = [sum(qv.get(g, 0.0) * w for g, w in doc.items()) for doc in docs]
        order = sorted(range(len(scores)), key=lambda i: (-scores[i], i))[: self.k]
        return [exs[i] for i in order]


def format_examples(examples):
    blocks = []
    for i, e in enumerate(examples, 1):
        blocks.append(f"Пример {i}.\nВопрос: {e['question']}\nSQL:\n```sql\n{e['sql']}\n```")
    return "\n\n".join(blocks)


def build_user(rec, schema, examples=None, cot=False):
    parts = [f"Схема базы данных:\n\n{schema}"]
    if examples:
        parts.append("Примеры:\n\n" + format_examples(examples))
    if cot:
        parts.append(
            "Сначала кратко объясни, какие таблицы, соединения и условия понадобятся. "
            "Затем напиши один SQL-запрос для SQLite в блоке ```sql ...```."
        )
    else:
        parts.append("Напиши один SQL-запрос для SQLite, который отвечает на вопрос. "
                     "Верни только SQL в блоке ```sql ...```.")
    parts.append(f"Вопрос: {rec['question']}")
    return "\n\n".join(parts)


def make_messages(rec, examples=None, cot=False):
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_user(rec, SCHEMAS[rec["db_id"]], examples, cot=cot)},
    ]


def qwen_generate(tok, model, messages, max_new_tokens=192, temperature=None, n=1):
    import torch

    prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = tok(prompt, return_tensors="pt").to(model.device)
    kwargs = dict(max_new_tokens=max_new_tokens, pad_token_id=tok.eos_token_id)
    if temperature is None or n == 1:
        kwargs["do_sample"] = False
    else:
        kwargs.update(do_sample=True, temperature=temperature, top_p=0.9, num_return_sequences=n)
    with torch.no_grad():
        out = model.generate(**inputs, **kwargs)
    n_in = inputs.input_ids.shape[1]
    return [tok.decode(out[i][n_in:], skip_special_tokens=True).strip() for i in range(out.shape[0])]


def result_signature(rows):
    """Канонический вид результата для голосования (порядок строк не важен)."""
    return "|".join(sorted(repr(tuple(r)) for r in rows))


def pick_by_majority(candidates, db_path):
    """candidates: список сырых ответов. Возвращает (raw, index, votes_info)."""
    parsed = []
    for raw in candidates:
        sql = extract_sql(raw)
        res = run_sql(db_path, sql) if sql else {"ok": False, "rows": None, "error": "no sql"}
        sig = result_signature(res["rows"]) if res["ok"] else None
        parsed.append((raw, sql, res, sig))
    counts = {}
    for _, _, _, sig in parsed:
        if sig is not None:
            counts[sig] = counts.get(sig, 0) + 1
    if counts:
        best_sig = max(counts.items(), key=lambda kv: (kv[1], -[p[3] for p in parsed].index(kv[0])))[0]
        for i, (raw, sql, res, sig) in enumerate(parsed):
            if sig == best_sig:
                return raw, i, {"counts": {str(k): v for k, v in counts.items()}, "chosen_sig": best_sig}
    return candidates[0], 0, {"counts": {}}


def run_method(method, records, train, retriever, tok, model, out_dir, split, max_new_tokens=192,
               limit=0, resume=True):
    out_path = os.path.join(out_dir, f"{method}_{split}.jsonl")
    done = {}
    if resume and os.path.exists(out_path):
        for x in load_jsonl(out_path):
            done[x["id"]] = x
    todo = records[:limit] if limit else records
    f = open(out_path, "a", encoding="utf-8")
    t0 = time.time()
    for i, rec in enumerate(todo):
        if rec["id"] in done:
            continue
        db_path = os.path.join(ROOT, "data", "databases", rec["db_id"] + ".sqlite")
        examples = retriever.get(rec) if method != "zero_shot" else None
        entry = {"id": rec["id"], "db_id": rec["db_id"], "method": method, "model": getattr(model, "name_or_path", "")}
        if method == "zero_shot":
            ans = qwen_generate(tok, model, make_messages(rec), max_new_tokens=max_new_tokens)[0]
            entry["raw_output"] = ans
        elif method in ("few_shot", "cot"):
            msgs = make_messages(rec, examples, cot=(method == "cot"))
            ans = qwen_generate(tok, model, msgs, max_new_tokens=max_new_tokens)[0]
            entry["raw_output"] = ans
            entry["few_shot_ids"] = [e["id"] for e in examples]
        elif method == "sc":
            msgs = make_messages(rec, examples)
            cands = qwen_generate(tok, model, msgs, max_new_tokens=max_new_tokens, temperature=0.7, n=3)
            chosen, idx, votes = pick_by_majority(cands, db_path)
            entry["raw_output"] = chosen
            entry["candidates"] = cands
            entry["chosen_index"] = idx
            entry["vote"] = votes
            entry["few_shot_ids"] = [e["id"] for e in examples]
        elif method == "repair":
            msgs = make_messages(rec, examples)
            first = qwen_generate(tok, model, msgs, max_new_tokens=max_new_tokens)[0]
            sql1 = extract_sql(first)
            res1 = run_sql(db_path, sql1) if sql1 else {"ok": False, "rows": None, "error": "no sql"}
            entry["first_raw_output"] = first
            entry["first_error"] = res1.get("error")
            entry["repair_attempted"] = False
            if (not res1["ok"]) or (res1["ok"] and len(res1["rows"]) == 0):
                entry["repair_attempted"] = True
                if not res1["ok"]:
                    feedback = ("При выполнении запроса произошла ошибка SQLite: "
                                + str(res1.get("error")) + ". Исправь запрос.")
                else:
                    feedback = ("Запрос выполнился, но вернул 0 строк. Проверь условия и исправь SQL.")
                msgs2 = msgs + [{"role": "assistant", "content": first},
                                {"role": "user", "content": feedback + " Верни только исправленный SQL в блоке ```sql ...```."}]
                second = qwen_generate(tok, model, msgs2, max_new_tokens=max_new_tokens)[0]
                entry["raw_output"] = second
            else:
                entry["raw_output"] = first
            entry["few_shot_ids"] = [e["id"] for e in examples]
        else:
            raise ValueError("unknown method " + method)
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        f.flush()
        if (i + 1) % 5 == 0 or i == len(todo) - 1:
            print(f"[{method}] {i + 1}/{len(todo)} done, {time.time() - t0:.0f}s", flush=True)
    f.close()


def load_qwen(model_id):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    bnb = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.float16,
        bnb_4bit_use_double_quant=True,
    )
    tok = AutoTokenizer.from_pretrained(model_id, trust_remote_code=True)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    model = AutoModelForCausalLM.from_pretrained(
        model_id, quantization_config=bnb, device_map="auto", torch_dtype=torch.float16
    )
    model.eval()
    return tok, model


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="Qwen/Qwen2.5-Coder-7B-Instruct")
    ap.add_argument("--methods", nargs="+", default=["zero_shot", "few_shot", "sc", "repair"])
    ap.add_argument("--split", default="test")
    ap.add_argument("--max-new-tokens", type=int, default=192)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out-dir", default=os.path.join(ROOT, "results"))
    ap.add_argument("--no-resume", action="store_true")
    args = ap.parse_args()

    random.seed(42)
    os.makedirs(args.out_dir, exist_ok=True)
    records = load_jsonl(os.path.join(ROOT, "data", args.split + ".jsonl"))
    train = load_jsonl(os.path.join(ROOT, "data", "train.jsonl"))
    retriever = FewShotRetriever(train, k=3)
    tok, model = load_qwen(args.model)
    model.name_or_path = args.model
    for m in args.methods:
        run_method(m, records, train, retriever, tok, model, args.out_dir, args.split,
                   max_new_tokens=args.max_new_tokens, limit=args.limit, resume=not args.no_resume)


if __name__ == "__main__":
    main()

"""Классический baseline: файнтюн ruT5-base на train (вопрос → SQL), генерация на test.

Запуск в Colab:
  python src/run_rut5.py --split test --epochs 6

Вход модели — список таблиц и вопрос; схема колонок не передаётся (честный «слабый» baseline).
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from eval_utils import load_jsonl  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLE_NAMES = {
    "ngpt": ["agencies", "routes", "stops", "calendar", "trips"],
    "metro": ["lines", "station_flow"],
    "ridership": ["monthly"],
    "tariffs": ["tariffs", "tariff_zones", "tariff_carriers"],
}


def make_input(rec):
    return "Таблицы: " + ", ".join(TABLE_NAMES[rec["db_id"]]) + ". Вопрос: " + rec["question"]


def main():
    import torch
    from torch.utils.data import DataLoader, Dataset
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="ai-forever/ruT5-base")
    ap.add_argument("--split", default="test")
    ap.add_argument("--epochs", type=int, default=6)
    ap.add_argument("--batch-size", type=int, default=8)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--max-new-tokens", type=int, default=160)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out-dir", default=os.path.join(ROOT, "results"))
    args = ap.parse_args()

    torch.manual_seed(42)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print("device:", device, "| model:", args.model, flush=True)
    try:
        tok = AutoTokenizer.from_pretrained(args.model)
    except Exception as e:
        print("fast tokenizer failed, fallback to slow:", repr(e)[:300], flush=True)
        tok = AutoTokenizer.from_pretrained(args.model, use_fast=False)
    model = AutoModelForSeq2SeqLM.from_pretrained(args.model).to(device)

    train = load_jsonl(os.path.join(ROOT, "data", "train.jsonl"))
    records = load_jsonl(os.path.join(ROOT, "data", args.split + ".jsonl"))
    if args.limit:
        records = records[: args.limit]

    class DS(Dataset):
        def __len__(self):
            return len(train)

        def __getitem__(self, i):
            return train[i]

    class Collate:
        def __call__(self, batch):
            xs = tok([make_input(r) for r in batch], padding=True, truncation=True, max_length=192)
            ys = tok([r["sql"] for r in batch], padding=True, truncation=True, max_length=256)
            labels = [[(t if t != tok.pad_token_id else -100) for t in seq] for seq in ys["input_ids"]]
            return (torch.tensor(xs["input_ids"]), torch.tensor(xs["attention_mask"]),
                    torch.tensor(labels))

    dl = DataLoader(DS(), batch_size=args.batch_size, shuffle=True, collate_fn=Collate())
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr)
    model.train()
    for ep in range(args.epochs):
        tot, nb = 0.0, 0
        t0 = time.time()
        for ids, mask, labels in dl:
            ids, mask, labels = ids.to(device), mask.to(device), labels.to(device)
            out = model(input_ids=ids, attention_mask=mask, labels=labels)
            loss = out.loss
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            tot += loss.item(); nb += 1
        print(f"epoch {ep + 1}/{args.epochs}: loss {tot / max(1, nb):.4f} ({time.time() - t0:.0f}s)", flush=True)

    os.makedirs(args.out_dir, exist_ok=True)
    out_path = os.path.join(args.out_dir, f"rut5_base_{args.split}.jsonl")
    model.eval()
    t0 = time.time()
    with open(out_path, "w", encoding="utf-8") as f:
        for i, rec in enumerate(records):
            enc = tok(make_input(rec), return_tensors="pt", truncation=True, max_length=192).to(device)
            with torch.no_grad():
                out = model.generate(**enc, max_new_tokens=args.max_new_tokens, num_beams=4)
            text = tok.decode(out[0], skip_special_tokens=True).strip()
            f.write(json.dumps({"id": rec["id"], "db_id": rec["db_id"], "method": "rut5_base",
                                "raw_output": text}, ensure_ascii=False) + "\n")
            if (i + 1) % 10 == 0 or i == len(records) - 1:
                print(f"[rut5] {i + 1}/{len(records)} ({time.time() - t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()

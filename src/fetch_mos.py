"""Скачивает датасеты с data.mos.ru через открытый API v2 (без ключа).

Как это работает:
1) GET /odata/datasets/{id}       — карточка набора (название, attributes, releaseNum)
2) POST /odataExports/status      — список готовых архивов по релизам
3) POST /odataExports/export      — попросить архив, если готового нет
4) GET  /odata/MEDIA/getFile?id=  — скачать zip
"""
import argparse
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
import zipfile

BASE = "https://data.mos.ru/api/v2"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept": "application/json",
    "Content-Type": "application/json",
}
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
META = os.path.join(ROOT, "data", "meta")
os.makedirs(RAW, exist_ok=True)
os.makedirs(META, exist_ok=True)


def http_json(url, body=None, timeout=120):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=HEADERS, method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def post(path, body, timeout=120):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode("utf-8"), headers=HEADERS, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def get_bytes(url, timeout=300):
    req = urllib.request.Request(url, headers={"User-Agent": HEADERS["User-Agent"]})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def get_dataset(dataset_id, fmt="JSON", max_wait=180):
    meta_path = os.path.join(META, f"{dataset_id}.json")
    detail = http_json(f"{BASE}/odata/datasets/{dataset_id}")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(detail, f, ensure_ascii=False, indent=1)

    gi = detail["generalInfo"]
    actual = detail.get("actualData") or {}
    release_num = actual.get("releaseNum")
    version_num = actual.get("versionNum", 1)
    attrs = detail["version"]["attributes"]
    print(f"[{dataset_id}] {gi['fullName']} | release {release_num}, v{version_num}, attrs {len(attrs)}")

    out_json = os.path.join(RAW, f"{dataset_id}.json")
    if os.path.exists(out_json) and os.path.getsize(out_json) > 0:
        print(f"  already have {out_json} ({os.path.getsize(out_json)} bytes)")
        return out_json

    files = post("/odataExports/status", {"datasetId": dataset_id, "format": fmt, "isAllVersions": True})
    match = [f for f in files if f.get("format") == fmt and f.get("versionNum") == version_num
             and f.get("releaseNum") == release_num]
    if not match or match[0].get("status") not in ("finished", "archive") or not match[0].get("fileId"):
        print("  no ready export, requesting...")
        body = {"datasetId": dataset_id, "format": [fmt], "version": version_num, "releaseNum": release_num}
        try:
            post("/odataExports/export", body)
        except Exception as e:
            print("  export request error:", e)
        deadline = time.time() + max_wait
        match = []
        while time.time() < deadline:
            time.sleep(5)
            files = post("/odataExports/status", {"datasetId": dataset_id, "format": fmt, "isAllVersions": True})
            match = [f for f in files if f.get("format") == fmt and f.get("versionNum") == version_num
                     and f.get("releaseNum") == release_num]
            if match and match[0].get("status") in ("finished", "archive") and match[0].get("fileId"):
                break
        if not match:
            raise RuntimeError(f"no export for {dataset_id}")
    file_id = match[0]["fileId"]
    print(f"  fileId {file_id}, {match[0].get('fileSize')}")
    blob = get_bytes(f"{BASE}/odata/MEDIA/getFile?id={file_id}")
    with open(os.path.join(RAW, f"{dataset_id}.zip"), "wb") as f:
        f.write(blob)
    z = zipfile.ZipFile(io.BytesIO(blob))
    names = z.namelist()
    print("  zip:", names)
    payload = None
    for n in names:
        if n.lower().endswith(".json"):
            payload = z.read(n)
            break
    if payload is None:
        raise RuntimeError(f"no json in zip: {names}")
    with open(out_json, "wb") as f:
        f.write(payload)
    try:
        d = json.loads(payload)
        print(f"  rows: {len(d) if isinstance(d, list) else type(d)}")
    except Exception as e:
        print("  json parse warn:", e)
    return out_json


TRANSPORT_IDS = {
    60664: "routes",
    60662: "stops",
    60665: "trips",
    60666: "calendar",
    60663: "transport_companies",
    62521: "ridership_monthly",
    62523: "ridership_yearly",
    62743: "metro_station_flow",
    62741: "metro_lines",
    658: "tariffs",
}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", type=int, nargs="*", default=list(TRANSPORT_IDS))
    args = ap.parse_args()
    for did in args.ids:
        try:
            get_dataset(did)
        except Exception as e:
            print(f"[{did}] FAILED: {e}", file=sys.stderr)

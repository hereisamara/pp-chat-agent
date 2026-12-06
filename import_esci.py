"""Download a small real ESCI sample and preserve raw responses and provenance.

The HF mirror joins Amazon's product and query tables. No new labels are generated.
Sampling uses a bounded slice of each released split. Query candidate pools are
only complete within that downloaded slice, not guaranteed complete in full ESCI.
"""
import argparse
import hashlib
import json
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent / "data" / "esci"
DATASET = "tasksource/esci"
UPSTREAM = "https://github.com/amazon-science/esci-data"
LABELS = {"Exact": "E", "Substitute": "S", "Complement": "C", "Irrelevant": "I"}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def fetch(url, filename, offline=False):
    path = ROOT / "raw" / filename
    if path.exists():
        return path.read_bytes()
    if offline:
        raise RuntimeError("Missing cached source: " + filename)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "esci-conversation-case-study/1.0"}), timeout=45) as response:
                raw = response.read(12_000_001)
            if len(raw) > 12_000_000:
                raise RuntimeError("Source response exceeded size limit")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            return raw
        except OSError:
            if attempt == 2:
                raise
            time.sleep(1)


def page(split, offset=0, offline=False):
    params = {"dataset": DATASET, "config": "default", "split": split, "offset": offset, "length": 100}
    url = "https://datasets-server.huggingface.co/rows?" + urllib.parse.urlencode(params)
    filename = "%s-seed-%d.json" % (split, offset)
    raw = fetch(url, filename, offline)
    data = json.loads(raw)
    if data.get("partial"):
        raise RuntimeError("Dataset server returned a partial result")
    if any(row.get("truncated_cells") for row in data["rows"]):
        raise RuntimeError("Dataset server truncated product text")
    source = {"url": url, "path": "raw/" + filename, "sha256": digest(raw), "bytes": len(raw)}
    return data, source


def build(rows_per_split=2000, offline=False):
    sources = []
    metadata = fetch("https://huggingface.co/api/datasets/" + DATASET, "mirror_metadata.json", offline)
    sources.append({"url": "https://huggingface.co/api/datasets/" + DATASET,
                    "path": "raw/mirror_metadata.json", "sha256": digest(metadata)})
    jobs = [(split, offset) for split in ("train", "test") for offset in range(0, rows_per_split, 100)]
    def download(job):
        data, source = page(job[0], offset=job[1], offline=offline)
        return job[0], data, source
    products, judgments, grouped, skipped = {}, [], {}, []
    conflicting_products = set()
    with ThreadPoolExecutor(max_workers=4) as pool:
        for split, data, source in pool.map(download, jobs):
            sources.append(source)
            for record in data["rows"]:
                row = record["row"]
                if row["product_locale"] != "us":
                    continue
                if "diffuser" in (row["query"] + " " + row["product_title"]).lower():
                    skipped.append({"split": split, "example_id": row["example_id"], "reason": "excluded product category"})
                    continue
                qid, pid = row["query_id"], row["product_id"]
                if not re.fullmatch(r"[A-Z0-9]{10}", pid):
                    raise RuntimeError("Invalid product ID")
                product = {"id": pid, "name": row["product_title"], "description": row["product_description"],
                    "features": row["product_bullet_point"], "brand": row["product_brand"], "color": row["product_color"],
                    "locale": "us", "price": None, "stock": None, "currency": None,
                    "source_url": "https://www.amazon.com/dp/" + pid, "source_dataset": UPSTREAM,
                    "source_revision": json.loads(metadata).get("sha"), "historical_snapshot": True}
                if pid in products and products[pid] != product:
                    conflicting_products.add(pid)
                products[pid] = product
                judgments.append({"query_id": qid, "query": row["query"], "product_id": pid,
                    "label": LABELS[row["esci_label"]], "split": split, "example_id": row["example_id"]})
                group = grouped.setdefault((split, qid), {"query_id": qid, "query": row["query"],
                    "split": split, "candidates": [], "candidate_pool_complete_in_full_dataset": False})
                group["candidates"].append(pid)
    # The joined mirror can contain multiple locale texts for one ID. Quarantine
    # every conflicting ID rather than choosing one version or counting duplicates.
    products = {pid: p for pid, p in products.items() if pid not in conflicting_products}
    dedup = {}
    pair_labels = {}
    conflicting_pairs = set()
    duplicate_count = 0
    for row in judgments:
        if row["product_id"] not in products:
            continue
        key = (row["split"], row["query_id"], row["product_id"])
        if key in pair_labels and pair_labels[key] != row["label"]:
            conflicting_pairs.add(key)
        pair_labels[key] = row["label"]
        if key in dedup:
            duplicate_count += 1
        dedup[key] = row
    judgments = [r for key, r in dedup.items() if key not in conflicting_pairs]
    retained = {(r["split"], r["query_id"], r["product_id"]) for r in judgments}
    groups = []
    for key, group in grouped.items():
        group["candidates"] = [pid for pid in group["candidates"] if (*key, pid) in retained]
        if group["candidates"]:
            groups.append(group)
    for group in groups:
        group["candidates"] = sorted(set(group["candidates"]))
    train_ids = {g["query_id"] for g in groups if g["split"] == "train"}
    test_ids = {g["query_id"] for g in groups if g["split"] == "test"}
    if train_ids & test_ids:
        raise RuntimeError("Query leakage across splits")
    ROOT.mkdir(parents=True, exist_ok=True)
    for name, data in (("products.json", sorted(products.values(), key=lambda p: p["id"])),
                       ("judgments.json", judgments), ("queries.json", groups)):
        (ROOT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    for name in ("LICENSE", "NOTICE", "README.md"):
        url = "https://raw.githubusercontent.com/amazon-science/esci-data/main/" + name
        raw = fetch(url, "upstream_" + name, offline)
        sources.append({"url": url, "path": "raw/upstream_" + name, "sha256": digest(raw)})
        if name in ("LICENSE", "NOTICE"):
            (ROOT / name).write_bytes(raw)
    manifest = {"dataset": UPSTREAM, "mirror": "https://huggingface.co/datasets/" + DATASET,
        "mirror_revision_observed": json.loads(metadata).get("sha"),
        "sampling": "First %d rows of each mirror split, retain US rows; exclude diffuser records. Product-ordered convenience slice; candidate groups may be incomplete." % rows_per_split,
        "api_revision_note": "Viewer rows/filter endpoints are not revision-pinned. Raw response hashes define this exact local snapshot; cached rebuild is authoritative.",
        "license": "Apache-2.0 (upstream project and mirror dataset card)",
        "products": len(products), "judgments": len(judgments),
        "query_counts": {s: sum(g["split"] == s for g in groups) for s in ("train", "test")},
        "excluded_groups": skipped, "sources": sources,
        "quarantined_conflicting_product_ids": sorted(conflicting_products),
        "quarantined_conflicting_judgment_pairs": [list(k) for k in sorted(conflicting_pairs)],
        "duplicate_judgments_removed": duplicate_count,
        "normalized_sha256": {n: digest((ROOT / n).read_bytes()) for n in ("products.json", "judgments.json", "queries.json")}}
    existing = ROOT / "manifest.json"
    manifest["downloaded_at"] = json.loads(existing.read_text())["downloaded_at"] if existing.exists() else datetime.now(timezone.utc).isoformat()
    existing.write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps({k: manifest[k] for k in ("products", "judgments", "query_counts", "excluded_groups")}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows-per-split", type=int, default=2000)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    if not 100 <= args.rows_per_split <= 10000 or args.rows_per_split % 100:
        parser.error("rows-per-split must be a multiple of 100 between 100 and 10000")
    build(args.rows_per_split, args.offline)

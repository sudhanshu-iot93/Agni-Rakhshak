"""Batch uploader for Edge Impulse Studio using the official HTTP Ingestion API.

Supports both:
  - Vision images (`ml_training/ei_vision_dataset`)
  - Multi-sensor CSV sequences (`ml_training/ei_sensors_dataset`)

Usage:
  python upload_to_edge_impulse.py --api-key ei_YOUR_KEY --dataset vision
  python upload_to_edge_impulse.py --api-key ei_YOUR_KEY --dataset sensors
  python upload_to_edge_impulse.py --dataset vision --dry-run
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
from pathlib import Path
import sys
import threading
import time

import requests

BASE_DIR = Path(__file__).resolve().parent
ENDPOINTS = {
    "training": "https://ingestion.edgeimpulse.com/api/training/files",
    "testing": "https://ingestion.edgeimpulse.com/api/testing/files",
}


def collect_items(dataset_root: Path, ext_filter: tuple[str, ...], max_per_class: int | None) -> list[tuple[str, str, Path]]:
    items: list[tuple[str, str, Path]] = []
    for split in ("training", "testing"):
        split_dir = dataset_root / split
        if not split_dir.is_dir():
            continue
        for cls_dir in sorted(split_dir.iterdir()):
            if not cls_dir.is_dir():
                continue
            label = cls_dir.name
            files = sorted(p for p in cls_dir.iterdir() if p.is_file() and p.suffix.lower() in ext_filter)
            if max_per_class is not None and split == "training":
                files = files[:max_per_class]
            for fpath in files:
                items.append((split, label, fpath))
    return items


def upload_one(
    session: requests.Session,
    api_key: str,
    split: str,
    label: str,
    fpath: Path,
    mime: str,
) -> tuple[bool, str]:
    url = ENDPOINTS[split]
    headers = {
        "x-api-key": api_key,
        "x-label": label,
        "x-disallow-duplicates": "1",
    }
    for attempt in range(3):
        try:
            with open(fpath, "rb") as f:
                resp = session.post(
                    url,
                    headers=headers,
                    files={"data": (fpath.name, f, mime)},
                    timeout=30,
                )
            if resp.status_code in (200, 201):
                return True, ""
            if resp.status_code in (429, 500, 502, 503, 504):
                time.sleep(1.5 * (attempt + 1))
                continue
            return False, f"HTTP {resp.status_code}: {resp.text[:180]}"
        except Exception as exc:
            if attempt == 2:
                return False, str(exc)
            time.sleep(1.0 * (attempt + 1))
    return False, "Max retries exceeded"


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload curated datasets to Edge Impulse Studio")
    parser.add_argument("--api-key", default=os.getenv("EI_API_KEY", ""), help="Edge Impulse Project API Key (ei_...)")
    parser.add_argument("--dataset", choices=["vision", "sensors"], required=True, help="Dataset to upload")
    parser.add_argument("--workers", type=int, default=6, help="Parallel upload threads (default: 6)")
    parser.add_argument("--max-per-train-class", type=int, default=None, help="Optional cap per training class")
    parser.add_argument("--dry-run", action="store_true", help="Count files without uploading")
    args = parser.parse_args()

    if args.dataset == "vision":
        root = BASE_DIR / "ei_vision_dataset"
        exts = (".jpg", ".jpeg", ".png")
        mime = "image/jpeg"
    else:
        root = BASE_DIR / "ei_sensors_dataset"
        exts = (".csv",)
        mime = "text/csv"

    items = collect_items(root, exts, args.max_per_train_class)
    if not items:
        print(f"No files found in {root}. Run download_and_prepare.py or generate_sensors_dataset.py first.")
        return 1

    summary: dict[str, int] = {}
    for split, label, _ in items:
        key = f"{split}/{label}"
        summary[key] = summary.get(key, 0) + 1

    print(f"Dataset root: {root}")
    for k, v in sorted(summary.items()):
        print(f"  {k}: {v} files")
    print(f"Total queued: {len(items)} files")

    if args.dry_run:
        return 0

    if not args.api_key or not args.api_key.startswith("ei_"):
        print("\nERROR: Pass your Edge Impulse Project API key with --api-key ei_... (or set EI_API_KEY).")
        print("Find it in Edge Impulse Studio -> Dashboard -> Keys -> API Keys.")
        return 2

    ok_count = 0
    fail_count = 0
    lock = threading.Lock()
    local_tls = threading.local()

    def _get_session() -> requests.Session:
        sess = getattr(local_tls, "sess", None)
        if sess is None:
            sess = requests.Session()
            local_tls.sess = sess
        return sess

    def _task(item: tuple[str, str, Path]) -> tuple[bool, str, Path]:
        split, label, fpath = item
        ok, err = upload_one(_get_session(), args.api_key, split, label, fpath, mime)
        return ok, err, fpath

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, min(12, args.workers))) as pool:
        futures = [pool.submit(_task, it) for it in items]
        for idx, fut in enumerate(as_completed(futures), start=1):
            ok, err, fpath = fut.result()
            with lock:
                if ok:
                    ok_count += 1
                else:
                    fail_count += 1
                    if fail_count <= 5:
                        print(f"[warn] {fpath.name}: {err}")
                if idx % 100 == 0 or idx == len(items):
                    elapsed = time.time() - t0
                    print(f"[{idx}/{len(items)}] uploaded={ok_count} failed={fail_count} ({elapsed:.1f}s)")

    print(f"Upload complete: {ok_count} succeeded, {fail_count} failed.")
    return 0 if fail_count == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

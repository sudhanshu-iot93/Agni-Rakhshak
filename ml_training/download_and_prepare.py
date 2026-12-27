"""Download, extract, validate, deduplicate, and curate real public fire/smoke/normal datasets
into clean Edge Impulse-ready folders (no physical webcam required).

Verified Open Sources:
  1. DeepQuestAI/Fire-Smoke-Dataset Release v1 (~3,000 real images: Fire, Smoke, Neutral)
  2. cair/Fire-Detection-Image-Dataset (~650+ real images inside .rar bundles: Fire, Normal)
"""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import zipfile

from PIL import Image, ImageOps
import requests

BASE_DIR = Path(__file__).resolve().parent
RAW_DIR = BASE_DIR / "raw_downloads"
OUT_DIR = BASE_DIR / "ei_vision_dataset"
TARGET_SIZE = (320, 240)  # Clean RGB JPEGs (~15 KB avg) fast to upload for Edge Impulse

SOURCES = [
    {
        "name": "deepquestai_v1",
        "url": "https://github.com/DeepQuestAI/Fire-Smoke-Dataset/releases/download/v1/FIRE-SMOKE-DATASET.zip",
        "zip_name": "FIRE-SMOKE-DATASET.zip",
    },
    {
        "name": "cair",
        "url": "https://github.com/cair/Fire-Detection-Image-Dataset/archive/refs/heads/master.zip",
        "zip_name": "CAIR-Fire-Detection.zip",
    },
]


def download_file(url: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 2_000_000:
        print(f"[cache hit] {dest.name} ({dest.stat().st_size / (1024*1024):.1f} MB)")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"[downloading] {url} ...")
    tmp = dest.with_suffix(".part")
    with requests.get(url, stream=True, timeout=120, allow_redirects=True) as resp:
        resp.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in resp.iter_content(chunk_size=1024 * 256):
                if chunk:
                    f.write(chunk)
    tmp.replace(dest)
    print(f"[saved] {dest.name} ({dest.stat().st_size / (1024*1024):.1f} MB)")


def infer_split_and_label(path_str: str) -> tuple[str, str] | None:
    low = path_str.replace("\\", "/").lower()
    if "/test/" in f"/{low}/" or low.startswith("test/"):
        split = "testing"
    elif "/train/" in f"/{low}/" or low.startswith("train/"):
        split = "training"
    else:
        split = "auto"

    parts = [p for p in low.split("/") if p]
    label = None
    for tok in reversed(parts[:-1]):
        if any(k in tok for k in ("fire", "flame")):
            label = "flame_source"
            break
        if "smoke" in tok:
            label = "smoke_hazard"
            break
        if any(k in tok for k in ("neutral", "normal", "nofire", "non_fire")):
            label = "normal"
            break

    if label is None:
        fname = parts[-1] if parts else low
        if "fire" in fname or "flame" in fname:
            label = "flame_source"
        elif "smoke" in fname:
            label = "smoke_hazard"
        elif "normal" in fname or "neutral" in fname:
            label = "normal"

    if label is None:
        return None
    return split, label


def ingest_image_bytes(
    raw_bytes: bytes,
    source_name: str,
    rel_key: str,
    split: str,
    label: str,
    seen_hashes: set[str],
    counts: dict,
    auto_items: dict[str, list[tuple[bytes, str]]],
) -> None:
    try:
        with Image.open(io.BytesIO(raw_bytes)) as im:
            im_rgb = ImageOps.exif_transpose(im).convert("RGB")
            fitted = ImageOps.fit(im_rgb, TARGET_SIZE, method=Image.Resampling.BILINEAR)
            sig = hashlib.sha256(fitted.resize((32, 24)).tobytes()).hexdigest()
            if sig in seen_hashes:
                counts["skipped_duplicate"]["total"] += 1
                return
            seen_hashes.add(sig)
            out_buf = io.BytesIO()
            fitted.save(out_buf, format="JPEG", quality=88, optimize=True)
            jpg_bytes = out_buf.getvalue()
    except Exception:
        counts["skipped_corrupt"]["total"] += 1
        return

    stem = hashlib.md5(rel_key.encode("utf-8", errors="ignore")).hexdigest()[:10]
    out_name = f"{source_name}_{label}_{stem}.jpg"
    if split == "auto":
        auto_items[label].append((jpg_bytes, out_name))
    else:
        dest = OUT_DIR / split / label / out_name
        dest.write_bytes(jpg_bytes)
        counts[split][label] += 1


def process_datasets() -> dict[str, dict[str, int]]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for src in SOURCES:
        try:
            download_file(src["url"], RAW_DIR / src["zip_name"])
        except Exception as exc:
            print(f"[warning] Failed to download {src['name']}: {exc}")

    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    for split in ("training", "testing"):
        for lbl in ("normal", "flame_source", "smoke_hazard"):
            (OUT_DIR / split / lbl).mkdir(parents=True, exist_ok=True)

    seen_hashes: set[str] = set()
    auto_items: dict[str, list[tuple[bytes, str]]] = {
        "normal": [],
        "flame_source": [],
        "smoke_hazard": [],
    }
    counts: dict[str, dict[str, int]] = {
        "training": {"normal": 0, "flame_source": 0, "smoke_hazard": 0},
        "testing": {"normal": 0, "flame_source": 0, "smoke_hazard": 0},
        "skipped_corrupt": {"total": 0},
        "skipped_duplicate": {"total": 0},
    }

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_root = Path(tmpdir)
        for src in SOURCES:
            zpath = RAW_DIR / src["zip_name"]
            if not zpath.exists():
                continue
            with zipfile.ZipFile(zpath, "r") as zf:
                for member in zf.infolist():
                    if member.is_dir():
                        continue
                    low = member.filename.lower()
                    if low.endswith((".jpg", ".jpeg", ".png", ".bmp", ".webp")):
                        mapped = infer_split_and_label(member.filename)
                        if mapped is None:
                            continue
                        split, label = mapped
                        ingest_image_bytes(
                            zf.read(member.filename),
                            src["name"],
                            member.filename,
                            split,
                            label,
                            seen_hashes,
                            counts,
                            auto_items,
                        )
                    elif low.endswith(".rar"):
                        rar_hint = "flame_source" if "fire" in Path(member.filename).name.lower() else (
                            "normal" if "normal" in Path(member.filename).name.lower() else None
                        )
                        if rar_hint is None:
                            continue
                        sub_dir = tmp_root / hashlib.md5(member.filename.encode("utf-8")).hexdigest()[:8]
                        sub_dir.mkdir(parents=True, exist_ok=True)
                        rar_file = sub_dir / "archive.rar"
                        rar_file.write_bytes(zf.read(member.filename))
                        res = subprocess.run(["tar", "-xf", str(rar_file), "-C", str(sub_dir)], capture_output=True)
                        if res.returncode != 0:
                            print(f"[warn] tar could not extract {member.filename}")
                            continue
                        for img_path in sorted(sub_dir.rglob("*")):
                            if img_path.is_file() and img_path.suffix.lower() in (".jpg", ".jpeg", ".png", ".bmp", ".webp"):
                                ingest_image_bytes(
                                    img_path.read_bytes(),
                                    src["name"],
                                    f"{member.filename}/{img_path.name}",
                                    "auto",
                                    rar_hint,
                                    seen_hashes,
                                    counts,
                                    auto_items,
                                )

    # Split remaining 'auto' real photos 80% training / 20% testing (zero augmentation leakage!)
    rng = random.Random(42)
    for label, items in auto_items.items():
        rng.shuffle(items)
        n_test = max(1, int(len(items) * 0.2)) if items else 0
        for idx, (jpg_bytes, out_name) in enumerate(items):
            split = "testing" if idx < n_test else "training"
            (OUT_DIR / split / label / out_name).write_bytes(jpg_bytes)
            counts[split][label] += 1

    manifest = {
        "target_resolution": f"{TARGET_SIZE[0]}x{TARGET_SIZE[1]}",
        "counts": counts,
        "total_images": sum(counts["training"].values()) + sum(counts["testing"].values()),
    }
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return counts


if __name__ == "__main__":
    process_datasets()

"""Evaluate local baseline separability on the 3,579 curated fire/smoke/normal images
before uploading to Edge Impulse Studio (uses Pillow + NumPy + scikit-learn only).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "ei_vision_dataset"
CLASSES = ["normal", "flame_source", "smoke_hazard"]


def featurize(img_path: Path) -> np.ndarray:
    with Image.open(img_path) as im:
        rgb = im.convert("RGB")
        small = np.asarray(rgb.resize((24, 18), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
        hsv = np.asarray(rgb.resize((48, 36), Image.Resampling.BILINEAR).convert("HSV"), dtype=np.float32)

    h = hsv[:, :, 0] / 255.0
    s = hsv[:, :, 1] / 255.0
    v = hsv[:, :, 2] / 255.0

    # Color statistics + warm flame ratio + low-saturation gray haze ratio
    flame_mask = ((h < 0.12) | (h > 0.92)) & (s > 0.45) & (v > 0.55)
    smoke_mask = (s < 0.22) & (v > 0.35) & (v < 0.85)
    stats = np.array(
        [
            flame_mask.mean(),
            smoke_mask.mean(),
            s.mean(),
            s.std(),
            v.mean(),
            v.std(),
            small[:, :, 0].mean() - small[:, :, 2].mean(),  # Red-Blue warmth bias
        ],
        dtype=np.float32,
    )
    return np.concatenate([stats, small.reshape(-1)])


def load_split(split: str) -> tuple[np.ndarray, np.ndarray]:
    xs, ys = [], []
    for idx, cls in enumerate(CLASSES):
        for p in sorted((DATA_DIR / split / cls).glob("*.jpg")):
            xs.append(featurize(p))
            ys.append(idx)
    return np.vstack(xs), np.array(ys)


def main() -> None:
    X_train, y_train = load_split("training")
    X_test, y_test = load_split("testing")

    clf = RandomForestClassifier(n_estimators=150, n_jobs=-1, random_state=42)
    clf.fit(X_train, y_train)
    preds = clf.predict(X_test)

    acc = float(accuracy_score(y_test, preds))
    cm = confusion_matrix(y_test, preds).tolist()
    rep = classification_report(y_test, preds, target_names=CLASSES)

    out = {
        "train_samples": int(len(y_train)),
        "test_samples": int(len(y_test)),
        "unseen_holdout_accuracy": round(acc, 4),
        "classes": CLASSES,
        "confusion_matrix": cm,
    }
    (DATA_DIR / "baseline_eval.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    print("\n--- Unseen Test Holdout Report (Local Baseline) ---\n", rep)


if __name__ == "__main__":
    main()

"""Generate a large, hardware-calibrated 4 Hz multi-sensor fusion dataset
for Edge Impulse (`sensors.eim`) and run local scikit-learn baseline evaluation.

Channels match AgniRakshak STM32 + config.py formulas:
  timestamp,pm25,mq2_ratio,mq135_ratio,flame,temp_c
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
import random
import shutil

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import StratifiedKFold, cross_val_predict

BASE_DIR = Path(__file__).resolve().parent
OUT_DIR = BASE_DIR / "ei_sensors_dataset"
SAMPLE_INTERVAL_MS = 250  # 4 Hz matching main.py loop
ROWS_PER_FILE = 12        # 3.0 seconds (> 2000ms Edge Impulse window)


def gen_sequence(label: str, rng: random.Random, np_rng: np.random.Generator) -> list[list[float]]:
    rows: list[list[float]] = []
    ambient_t = rng.uniform(23.0, 30.5)

    if label == "normal":
        pm_base = rng.uniform(10.0, 34.0)
        mq2_base = rng.uniform(0.92, 1.10)
        mq135_base = rng.uniform(0.92, 1.12)
        for i in range(ROWS_PER_FILE):
            # Simulate realistic L298N PWM motor ripple & mild room dust drift
            motor_spike = rng.uniform(0.0, 8.0) if (i % 5 == 0) else 0.0
            pm = max(4.0, pm_base + motor_spike + np_rng.normal(0, 2.2))
            mq2 = max(0.82, mq2_base + np_rng.normal(0, 0.03))
            mq135 = max(0.82, mq135_base + np_rng.normal(0, 0.03))
            ir = max(0.0, min(0.14, rng.uniform(0.0, 0.08) + abs(np_rng.normal(0, 0.02))))
            temp = ambient_t + np_rng.normal(0, 0.15)
            rows.append([i * SAMPLE_INTERVAL_MS, round(pm, 1), round(mq2, 3), round(mq135, 3), round(ir, 3), round(temp, 2)])

    elif label == "smoke_early":
        pm_start = rng.uniform(25.0, 55.0)
        pm_slope = rng.uniform(9.0, 24.0)
        mq2_start = rng.uniform(1.05, 1.25)
        mq2_slope = rng.uniform(0.07, 0.16)
        mq135_start = rng.uniform(1.05, 1.22)
        mq135_slope = rng.uniform(0.05, 0.13)
        t_slope = rng.uniform(0.08, 0.35)
        for i in range(ROWS_PER_FILE):
            pm = max(10.0, pm_start + i * pm_slope + np_rng.normal(0, 4.0))
            mq2 = max(0.95, mq2_start + i * mq2_slope + np_rng.normal(0, 0.04))
            mq135 = max(0.95, mq135_start + i * mq135_slope + np_rng.normal(0, 0.04))
            ir = max(0.0, min(0.28, rng.uniform(0.02, 0.18) + np_rng.normal(0, 0.03)))
            temp = ambient_t + i * t_slope + np_rng.normal(0, 0.2)
            rows.append([i * SAMPLE_INTERVAL_MS, round(pm, 1), round(mq2, 3), round(mq135, 3), round(ir, 3), round(temp, 2)])

    elif label == "fire_confirmed":
        ir_level = rng.uniform(0.55, 0.96)
        pm_level = rng.uniform(85.0, 320.0)
        mq2_level = rng.uniform(1.45, 2.70)
        mq135_level = rng.uniform(1.35, 2.35)
        t_elev = rng.uniform(7.5, 28.0)
        # Allow both flame+smoke and safe controlled strong-IR/thermal test signatures
        safe_ir_test_only = rng.random() < 0.28
        for i in range(ROWS_PER_FILE):
            ir = min(1.0, max(0.45, ir_level + np_rng.normal(0, 0.04)))
            if safe_ir_test_only:
                pm = max(12.0, rng.uniform(16.0, 42.0) + np_rng.normal(0, 2.5))
                mq2 = max(0.95, rng.uniform(1.00, 1.18) + np_rng.normal(0, 0.03))
                mq135 = max(0.95, rng.uniform(0.98, 1.15) + np_rng.normal(0, 0.03))
                temp = ambient_t + rng.uniform(2.0, 9.0) + np_rng.normal(0, 0.3)
            else:
                pm = max(50.0, pm_level + i * 6.0 + np_rng.normal(0, 8.0))
                mq2 = max(1.25, mq2_level + np_rng.normal(0, 0.07))
                mq135 = max(1.20, mq135_level + np_rng.normal(0, 0.06))
                temp = ambient_t + t_elev + i * 0.25 + np_rng.normal(0, 0.4)
            rows.append([i * SAMPLE_INTERVAL_MS, round(pm, 1), round(mq2, 3), round(mq135, 3), round(ir, 3), round(temp, 2)])

    elif label == "false_alarm_light":
        # Flashlight sweep across IR or momentary dust puff that decays fast with no gas/temp surge
        glitch_idx = rng.randint(2, 6)
        flashlight_burst = rng.random() < 0.7
        for i in range(ROWS_PER_FILE):
            if flashlight_burst:
                ir = rng.uniform(0.32, 0.62) if abs(i - glitch_idx) <= 1 else rng.uniform(0.02, 0.12)
                pm = max(8.0, rng.uniform(14.0, 32.0) + np_rng.normal(0, 2.0))
            else:
                ir = max(0.0, rng.uniform(0.01, 0.09))
                pm = rng.uniform(95.0, 155.0) if i == glitch_idx else rng.uniform(18.0, 38.0)
            mq2 = max(0.88, rng.uniform(0.94, 1.10) + np_rng.normal(0, 0.03))
            mq135 = max(0.88, rng.uniform(0.94, 1.12) + np_rng.normal(0, 0.03))
            temp = ambient_t + np_rng.normal(0, 0.15)
            rows.append([i * SAMPLE_INTERVAL_MS, round(pm, 1), round(mq2, 3), round(mq135, 3), round(ir, 3), round(temp, 2)])

    return rows


def extract_window_features(rows: list[list[float]]) -> list[float]:
    arr = np.array(rows, dtype=np.float64)[:, 1:]  # 5 sensor cols
    means = arr.mean(axis=0)
    stds = arr.std(axis=0)
    maxs = arr.max(axis=0)
    deltas = arr[-1] - arr[0]
    return np.concatenate([means, stds, maxs, deltas]).tolist()


def main() -> None:
    rng = random.Random(2026)
    np_rng = np.random.default_rng(2026)

    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    classes = ["normal", "smoke_early", "fire_confirmed", "false_alarm_light"]
    files_per_class = {"training": 150, "testing": 40}  # 760 CSV files = 9,120 rows!

    X, y = [], []
    header = ["timestamp", "pm25", "mq2_ratio", "mq135_ratio", "flame", "temp_c"]

    for split, n_files in files_per_class.items():
        split_dir = OUT_DIR / split
        split_dir.mkdir(parents=True, exist_ok=True)
        for cls in classes:
            cls_dir = split_dir / cls
            cls_dir.mkdir(parents=True, exist_ok=True)
            for idx in range(n_files):
                seq = gen_sequence(cls, rng, np_rng)
                fpath = cls_dir / f"{cls}.{idx:04d}.csv"
                with open(fpath, "w", newline="", encoding="utf-8") as f:
                    w = csv.writer(f)
                    w.writerow(header)
                    w.writerows(seq)
                X.append(extract_window_features(seq))
                y.append(cls)

    # Local sanity evaluation with scikit-learn
    X_np = np.array(X)
    y_np = np.array(y)
    clf = RandomForestClassifier(n_estimators=120, random_state=42)
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    preds = cross_val_predict(clf, X_np, y_np, cv=skf)
    acc = float((preds == y_np).mean())
    report = classification_report(y_np, preds, output_dict=False)
    cm = confusion_matrix(y_np, preds, labels=classes).tolist()

    summary = {
        "total_csv_files": len(X),
        "total_rows": len(X) * ROWS_PER_FILE,
        "classes": classes,
        "local_baseline_5fold_cv_accuracy": round(acc, 4),
        "confusion_matrix_labels": classes,
        "confusion_matrix": cm,
    }
    (OUT_DIR / "sensor_dataset_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print("\n--- Classification Report (5-fold CV Baseline) ---\n", report)


if __name__ == "__main__":
    main()

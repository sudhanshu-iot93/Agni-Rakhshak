"""Train a compact 2-layer MLPClassifier on the 4 Hz multi-sensor fusion dataset
and export pure-NumPy inference weights (`sensors_mlp.json`) for Arduino UNO Q.

Zero external ML runtime dependencies needed on UNO Q (pure NumPy inference)!
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
from sklearn.metrics import accuracy_score, classification_report
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "ei_sensors_dataset"
OUT_JSON = BASE_DIR.parent / "firmware" / "unoq_agnirakshak" / "models" / "sensors_mlp.json"
CLASSES = ["normal", "smoke_early", "fire_confirmed", "false_alarm_light"]


def extract_features(rows: list[list[float]]) -> np.ndarray:
    arr = np.array(rows, dtype=np.float64)[:, 1:]  # [pm25, mq2_ratio, mq135_ratio, flame, temp_c]
    means = arr.mean(axis=0)
    stds = arr.std(axis=0)
    maxs = arr.max(axis=0)
    deltas = arr[-1] - arr[0]
    return np.concatenate([means, stds, maxs, deltas])


def load_split(split: str) -> tuple[np.ndarray, np.ndarray]:
    xs, ys = [], []
    for idx, cls in enumerate(CLASSES):
        for p in sorted((DATA_DIR / split / cls).glob("*.csv")):
            with open(p, "r", encoding="utf-8") as f:
                r = list(csv.reader(f))[1:]
            rows = [[float(x) for x in row] for row in r if row]
            xs.append(extract_features(rows))
            ys.append(idx)
    return np.vstack(xs), np.array(ys)


def main() -> None:
    X_train, y_train = load_split("training")
    X_test, y_test = load_split("testing")

    scaler = StandardScaler()
    X_tr_s = scaler.fit_transform(X_train)
    X_te_s = scaler.transform(X_test)

    mlp = MLPClassifier(hidden_layer_sizes=(32, 16), max_iter=400, random_state=42)
    mlp.fit(X_tr_s, y_train)
    preds = mlp.predict(X_te_s)
    acc = float(accuracy_score(y_test, preds))
    print(f"SENSORS_MLP_HOLDOUT_ACCURACY: {acc:.4f}")
    print(classification_report(y_test, preds, target_names=CLASSES))

    export_obj = {
        "classes": CLASSES,
        "scaler_mean": scaler.mean_.tolist(),
        "scaler_scale": scaler.scale_.tolist(),
        "coefs": [w.tolist() for w in mlp.coefs_],
        "intercepts": [b.tolist() for b in mlp.intercepts_],
        "holdout_accuracy": round(acc, 4),
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(export_obj), encoding="utf-8")
    print(f"Exported pure-NumPy MLP -> {OUT_JSON} ({OUT_JSON.stat().st_size} bytes)")


if __name__ == "__main__":
    main()

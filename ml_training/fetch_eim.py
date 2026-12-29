"""Build and download a compiled Linux ARM64 / Arduino UNO Q .eim model
directly from Edge Impulse Studio via your Project API key.

Usage:
  python fetch_eim.py --api-key ei_YOUR_KEY --project-id 1201178 --list-targets
  python fetch_eim.py --api-key ei_YOUR_KEY --project-id 1201178 --target runner-linux-aarch64 --model-type float32
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
import time
import zipfile
import io

import requests

BASE_API = "https://studio.edgeimpulse.com/v1/api"
DEFAULT_OUT = Path(__file__).resolve().parent.parent / "firmware" / "unoq_agnirakshak" / "models" / "vision.eim"


def main() -> int:
    parser = argparse.ArgumentParser(description="Build & download Edge Impulse .eim for UNO Q")
    parser.add_argument("--api-key", default=os.getenv("EI_API_KEY", ""), help="Edge Impulse Project API Key (ei_...)")
    parser.add_argument("--project-id", type=int, default=1201178, help="Edge Impulse Project ID")
    parser.add_argument("--target", default="runner-linux-aarch64", help="Deployment format slug")
    parser.add_argument("--model-type", choices=["float32", "int8"], default="float32", help="Model precision")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="Output .eim path")
    parser.add_argument("--list-targets", action="store_true", help="List Linux/Arduino targets and exit")
    args = parser.parse_args()

    if not args.api_key.startswith("ei_"):
        print("ERROR: Provide --api-key ei_...")
        return 2

    headers = {"x-api-key": args.api_key}

    r = requests.get(f"{BASE_API}/{args.project_id}/deployment/targets", headers=headers, timeout=20)
    r.raise_for_status()
    targets = r.json().get("targets", [])

    if args.list_targets:
        for t in targets:
            fmt = t.get("format", "")
            name = t.get("name", "")
            if any(k in (fmt + " " + name).lower() for k in ("linux", "aarch64", "uno", "runner")):
                print(f"{fmt:32s} | {name} | variants={[v.get('variant') for v in t.get('modelVariants', [])]}")
        return 0

    # Fallback: prefer exact match, else search Arduino UNO Q / Linux aarch64 runner
    valid_formats = {t.get("format", "") for t in targets}
    target = args.target
    if target not in valid_formats:
        for candidate in ("runner-linux-aarch64", "arduino-uno-q", "linux-aarch64"):
            if candidate in valid_formats:
                target = candidate
                break

    print(f"[1/3] Triggering Edge Impulse build: target={target}, modelType={args.model_type}")
    payload = {"engine": "tflite", "modelType": args.model_type}
    job_resp = requests.post(
        f"{BASE_API}/{args.project_id}/jobs/build-ondevice-model",
        params={"type": target},
        headers=headers,
        json=payload,
        timeout=30,
    )
    if job_resp.status_code >= 400:
        print(f"Build trigger error ({job_resp.status_code}): {job_resp.text}")
        return 1
    job_id = job_resp.json().get("id")
    print(f"      Job ID: {job_id} — waiting for cloud compilation...")

    t0 = time.time()
    while True:
        st = requests.get(f"{BASE_API}/{args.project_id}/jobs/{job_id}/status", headers=headers, timeout=20).json()
        job = st.get("job", {})
        if job.get("finished"):
            if job.get("finishedSuccessful"):
                print(f"[2/3] Build completed in {time.time() - t0:.1f}s!")
                break
            print(f"Build FAILED: {job}")
            return 1
        time.sleep(3)

    print(f"[3/3] Downloading .eim binary -> {args.out}")
    dl = requests.get(
        f"{BASE_API}/{args.project_id}/deployment/download",
        params={"type": target, "modelType": args.model_type},
        headers=headers,
        timeout=120,
    )
    dl.raise_for_status()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    content = dl.content
    # Some Edge Impulse deployment endpoints return raw ELF .eim, others wrap in a .zip
    if content[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            eim_names = [n for n in zf.namelist() if n.endswith(".eim")]
            pick = eim_names[0] if eim_names else zf.namelist()[0]
            out_path.write_bytes(zf.read(pick))
            print(f"      Extracted {pick} -> {out_path} ({out_path.stat().st_size / (1024*1024):.2f} MB)")
    else:
        out_path.write_bytes(content)
        print(f"      Saved {out_path} ({out_path.stat().st_size / (1024*1024):.2f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

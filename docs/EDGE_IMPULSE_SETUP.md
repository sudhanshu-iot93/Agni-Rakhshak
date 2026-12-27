# Edge Impulse AI Dataset, Training & UNO Q Deployment Guide

Project AgniRakshak (`GITACVPS004`) runs **Edge Impulse** models on the **Arduino UNO Q (`Qualcomm QRB2210` Linux MPU)** alongside deterministic OpenCV + multi-sensor fusion safety logic (`firmware/unoq_agnirakshak/python/ai_engine.py`).

> **Competition Safety Rule (`GITACVPS004`):** Collect all vision and sensor datasets using **safe smoke-free test stimuli** (red/amber/UV-IR LED test torches, heat gun/warm mug/resistor loads for thermal, IPA wipe/safe electronics tester or clean mist/flour/incense strictly if explicitly permitted indoors — never uncontrolled flame or toxic chemicals).

> **No Physical Webcam Yet? Pre-Curated Datasets Are Already Ready in `ml_training/`:**
> - **Vision Dataset (`ml_training/ei_vision_dataset`):** `3,579` verified `320×240` RGB JPEGs (`3,153` train / `426` test across `normal`, `flame_source`, `smoke_hazard` from `DeepQuestAI/Fire-Smoke-Dataset` + `CAIR`).
> - **Sensor Fusion Dataset (`ml_training/ei_sensors_dataset`):** `760` balanced `4 Hz` CSV sequences (`9,120` rows across `normal`, `smoke_early`, `fire_confirmed`, `false_alarm_light`).
> - Upload either directly from PowerShell using [upload_to_edge_impulse.py](file:///c:/Users/sudha/chakravyuh%20hackathon/ml_training/upload_to_edge_impulse.py):
>   ```powershell
>   python upload_to_edge_impulse.py --api-key ei_YOUR_KEY --dataset vision
>   python upload_to_edge_impulse.py --api-key ei_YOUR_KEY --dataset sensors
>   ```

---

## Part 1 — Completely Defined Datasets to Train Both Models

Train **Model 1 (`vision.eim` — USB Webcam)** first (highest demo impact), and optionally **Model 2 (`sensors.eim` — Multi-Sensor CSV)**.

### Dataset A: Vision Fire & Hazard Model (`models/vision.eim`)

* **Impulse Type:** Image Classification (simplest, fastest) or **FOMO Object Detection** (recommended if you want bounding coordinates of small flame torches at 96×96 or 160×160 RGB).
* **Exact Target Image Spec:** `480 × 360` JPEG (what UNO Q's webcam captures), auto-resized by Edge Impulse DSP block to `96 × 96` (FOMO) or `160 × 160` RGB (MobileNetV2).
* **Recommended Classes & Exact Sample Counts (Minimum 400 total images -> Production 800+ images):**

| Class Label (Exact Spelling!) | Minimum Samples | Production Target | What to Capture (Varied Angles, Distances `0.3m–2.5m`, Bright & Dim Lighting) |
| :--- | :---: | :---: | :--- |
| **`normal`** | 120 | 250 | Empty corridor floors, cardboard/foam arena walls, table legs, white floor tape, shiny plastic bottles, **overhead fluorescent/LED room lights & sunlight reflections** (critical negative examples to kill false alarms!). |
| **`flame_source`** | 120 | 250 | Safe test flame stimuli used at competition: IR/red/amber LED fire beacon, smartphone screen showing bright orange/amber flicker at 0.3–2.0 m, candle/lighter test target held safely in frame if allowed, plus partially occluded corners. |
| **`smoke_hazard`** *(optional 3rd class)* | 80 | 150 | Diffused mist/steam plume, haze silhouette in front of LED/wall, or visual smoke simulator target. |
| **`obstacle_marker`** *(optional 4th class)* | 80 | 150 | Boxes, stanchions, and `DICT_4X4_50` ArUco Zone Markers (IDs `0, 1, 2, 3`) mounted at arena corners so your classifier recognizes landmarks cleanly without confusing them with fire. |

* **Important Keyword Match in `ai_engine.py`:**
  Keep hazard class names containing **`fire`**, **`flame`**, **`smoke`**, or **`hazard`** (e.g., `flame_source`, `smoke_hazard`) and non-hazard classes as `normal` / `background` / `obstacle_marker` — `AgniAIEngine.analyze_camera()` checks those exact keywords automatically!

* **Data Split & Capture Discipline:**
  * Split **80% Training / 20% Testing** inside Edge Impulse (ensure test images come from *different patrol runs/lighting angles* than training so accuracy isn't inflated).
  * Rotate turret servo `35°–145°` and drive rover at slow cruise while capturing so motion blur and exposure shifts match real arena runs!

#### How to Capture Clean Images Directly on Your UNO Q (Built-In Endpoint!)

Your deployed UNO Q backend ALREADY exposes `/api/dataset/capture` to save **raw un-annotated webcam JPEGs** directly onto `/home/arduino/ArduinoApps/agnirakshak/dataset/<label>/`:

```powershell
# PowerShell on your laptop while driving/placing props in front of the UNO Q USB webcam:
Invoke-RestMethod -Method Post "http://10.151.120.178:8085/api/dataset/capture?label=normal"
Invoke-RestMethod -Method Post "http://10.151.120.178:8085/api/dataset/capture?label=flame_source"

# Check how many frames are saved per class:
Invoke-RestMethod "http://10.151.120.178:8085/api/dataset/stats"
```

Pull the captured dataset folders off UNO Q to your PC via ADB to upload into Edge Impulse Studio:
```powershell
adb pull /home/arduino/ArduinoApps/agnirakshak/dataset .\ei_dataset
```

---

### Dataset B: Multi-Sensor Fusion Time-Series Model (`models/sensors.eim`)

* **Sampling Frequency:** `4 Hz` (`250 ms` per sample, matching `main.py`'s `step_once()` 4Hz loop!).
* **Window Size:** `2000 ms` (`8` samples per window), Window Increase: `500 ms` (`2` samples stride).
* **Exact 5 Input Channels (`CSV Header Order` — Must Match `ai_engine.py` Line 604!):**

| Column | Channel Name | Unit / Scale | Normal Range | Fault / Hazard Example |
| :---: | :--- | :--- | :---: | :--- |
| 1 | `timestamp` | `ms` (0, 250, 500, ...) | monotonic | monotonic |
| 2 | `pm25` | `µg/m³` (Sharp GP2Y1014) | `10 – 45` | `90 – 380` |
| 3 | `mq2_ratio` | `V_now / V_baseline` (MQ-2) | `0.90 – 1.15` | `1.45 – 2.80` |
| 4 | `mq135_ratio` | `V_now / V_baseline` (MQ-135) | `0.90 – 1.15` | `1.40 – 2.50` |
| 5 | `flame` | `0.00 – 1.00` (Max 4-Way IR) | `0.00 – 0.12` | `0.45 – 0.98` |
| 6 | `temp_c` | `°C` (AHT30) | `22.0 – 31.0` | `36.0 – 65.0` |

* **Exact Classes (`ai_engine.py` Looks for `fire_confirmed` and `smoke_early`!):**
  1. **`normal`** (60+ windows = ~2 minutes): Clean idle + driving + motor PWM spikes (`L298N` current ripple false-alarm immunization!) + room sunlight.
  2. **`smoke_early`** (60+ windows): Sharp PM2.5 + MQ-2/MQ-135 rising over 3–6 seconds with low flame (`0.0–0.2`) — teaches pre-ignition smolder detection.
  3. **`fire_confirmed`** (60+ windows): High IR (`0.55–0.98`) + elevated thermal (`temp_c >= 36`) and/or smoke/gas.
  4. **`false_alarm_light`** (40+ windows): Bright torch/flashlight swept across IR sensors without gas/smoke/thermal shift, or brief dust puff that settles < 1s.

* **Recording Real CSV Logs From UNO Q:**
  1. Run arena rehearsals via `http://<UNOQ_IP>:8085/`.
  2. Download full CSV telemetry anytime:
     `http://10.151.120.178:8085/api/logs/export?format=csv`
  3. Slice or export windows with columns `timestamp,pm25,mq2_ratio,mq135_ratio,flame,temp_c` named `normal.<id>.csv`, `smoke_early.<id>.csv`, `fire_confirmed.<id>.csv`, `false_alarm_light.<id>.csv` and upload in **Edge Impulse Studio -> Data acquisition -> CSV Wizard**.

---

## Part 2 — Step-by-Step Training in Edge Impulse Studio

### 1. Create Project & Upload Data
1. Go to [studio.edgeimpulse.com](https://studio.edgeimpulse.com) -> **Create new project** (e.g., `AgniRakshak-Vision`).
2. **Data acquisition -> Upload data**:
   - Upload each `ei_dataset/<class>/*.jpg` batch and set **Label** = folder name (`normal`, `flame_source`, `smoke_hazard`) with **Split** = `Automatically split between training and testing` (80/20).
   - If using **FOMO**, go to **Labeling queue** and draw tight bounding boxes around the flame/hazard prop in every `flame_source` frame.

### 2. Design & Train the Impulse (Vision Example)
1. **Impulse design -> Create impulse**:
   - **Image data:** `160 × 160` (classification) or `96 × 96` (FOMO), Resize mode: **Fit shortest axis**.
   - **Processing block:** `Image` (Color depth: **RGB**).
   - **Learning block:**
     - **Transfer Learning (Images)** -> choose `MobileNetV2 0.35` (great accuracy + ~25ms inference on UNO Q ARM64!), OR
     - **Object Detection (Images)** -> choose `FOMO (MobileNetV2 0.35)`.
2. **Save Impulse** -> open **Image** DSP block -> **Save parameters** -> **Generate features**.
   - Check the **Feature Explorer** 3D scatter plot: `normal` and `flame_source` clusters should clearly separate. If points overlap, inspect mislabeled blurry frames!
3. Open **Transfer learning / Object detection** block:
   - Training cycles: `25–35` epochs, Learning rate: `0.0005` (`Classification`) / `0.001` (`FOMO`).
   - Enable **Data augmentation** (random flip, slight brightness/crop jitter) so it generalizes across arena rooms!
   - Click **Start training**. Aim for **> 92% validation accuracy**.

### 3. Validate on Unseen Holdout Test Set
1. Open **Model testing -> Classify all**.
2. Inspect the Confusion Matrix: false positives on `normal` (e.g. ceiling glare misclassified as `flame_source`) should be `< 3%`. Add problematic glare frames into `normal` and retrain if needed.

### 4. Build Sensor Fusion Impulse (`sensors.eim` — Optional Second Project)
1. **Create impulse** -> **Time series data** (`Window size: 2000 ms`, `Window increase: 500 ms`, `Frequency: 4 Hz`).
2. Processing block: **Spectral Analysis** or **Raw Data** (Scale axes `1`, Flatten / Min-Max statistics works fast for tabular sensors).
3. Learning block: **Classification (Keras)** -> tiny 2-layer MLP (`32 -> 16` neurons, `30–50` epochs) -> Export `.eim`.

---

## Part 3 — Step-by-Step Deployment of `.eim` to Arduino UNO Q

Your UNO Q **already has `ghcr.io/arduino/app-bricks/ei-models-runner:0.12.1` cached locally** — so you do NOT need to pip-install `edge_impulse_linux` inside Python or modify `requirements.txt`! `ai_engine.py` auto-detects Edge Impulse models over HTTP (`:1337` / `:1338`) and supports **both Classification (`MobileNetV2`) and FOMO bounding boxes**.

### Step 1: Export `.eim` from Edge Impulse Studio
1. Open your trained Edge Impulse project -> **Deployment** (left menu).
2. In the deployment search bar, select **Linux (AARCH64)** (ARMv8 64-bit, matching Qualcomm `QRB2210`).
3. Under Optimization, pick **Quantized (int8)** (`~15–25 ms` per frame; lower CPU/heat on battery).
4. Click **Build** and save the downloaded file (e.g. `agni-vision-linux-aarch64.eim`, optionally `agni-sensors-linux-aarch64.eim`).

### Step 2: Copy `.eim` to the UNO Q over ADB
```powershell
$adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
& $adb shell "mkdir -p /home/arduino/.arduino-bricks/ei-models"
& $adb push .\agni-vision-linux-aarch64.eim /home/arduino/.arduino-bricks/ei-models/vision.eim
# Optional sensor fusion model:
# & $adb push .\agni-sensors-linux-aarch64.eim /home/arduino/.arduino-bricks/ei-models/sensors.eim
& $adb shell "chmod +x /home/arduino/.arduino-bricks/ei-models/*.eim"
```

### Step 3: Start the Local Edge Impulse `.eim` Runner Service on UNO Q
Launch the pre-installed `ei-models-runner:0.12.1` container on port `1338` (`unless-stopped`, survives `arduino-app-cli app restart` and reboots automatically!):

```powershell
& $adb shell "docker rm -f agni-ei-vision 2>/dev/null || true; docker run -d --name agni-ei-vision --restart unless-stopped -p 1338:1337 -v /home/arduino/.arduino-bricks/ei-models:/ei-models ghcr.io/arduino/app-bricks/ei-models-runner:0.12.1 --model-file /ei-models/vision.eim --run-http-server 1337 --dont-print-predictions"
```

*(Optional for `sensors.eim`:)*
```powershell
& $adb shell "docker rm -f agni-ei-sensors 2>/dev/null || true; docker run -d --name agni-ei-sensors --restart unless-stopped -p 1339:1337 -v /home/arduino/.arduino-bricks/ei-models:/ei-models ghcr.io/arduino/app-bricks/ei-models-runner:0.12.1 --model-file /ei-models/sensors.eim --run-http-server 1337 --dont-print-predictions"
```

### Step 4: Verify Live Edge Impulse Inference on UNO Q
1. Check `GET http://10.151.120.178:8085/api/health`:
   - Confirm **`"edge_impulse_vision": true`** and `"vision_http_url"` points cleanly to your runner on port `1338`.
2. Open **`http://10.151.120.178:8085/`** -> **Rover Visual Feed**:
   - The overlay badge now switches from `opencv-hsv` to **`edge-impulse-eim`** (or **`edge-impulse-fomo`** with red bounding boxes drawn around detected hazard regions!).
3. Test safely in front of the USB webcam using your competition flame LED beacon and verify `CONFIRMED_ALERT` + beacon siren trigger cleanly (`> 0.78` confidence) with zero glare false alarms!

---

## 4. Future SLM (Small Language Model) Extension

Your UNO Q has `ghcr.io/arduino/app-bricks/llamacpp-runner:0.12.1` pre-loaded. Once physical trials are complete, `IncidentAdvisor` in `ai_engine.py` can query a quantized local `1B–3B` GGUF model via HTTP on alert triggers (`newly_confirmed`) to enrich responder briefs with zone-specific hazard context without slowing down the 30 FPS vision or 4 Hz control loop.

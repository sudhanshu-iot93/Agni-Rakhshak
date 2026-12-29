# Hardware Wiring & Power Guide — AgniRakshak (`GITACVPS004`)

This guide covers every electrical connection for the **Arduino UNO Q Rover** (L298N + 4DC motors + AeroSense Edge sensors + 4-way IR Flame + Pan-Turret Ultrasonic & USB Webcam) and the **Arduino UNO R4 WiFi Desk Beacon**.

> **CRITICAL SAFETY RULE FOR UNO Q (`STM32U585`):**
> Unlike classic 5V UNO R3/R4 boards, the **Arduino UNO Q header pins (`D0–D13`, `A0–A5`) operate at 3.3V logic**. `A0` and `A1` are explicitly **not 5V tolerant**. Every 5V sensor output (`ECHO`, `Sharp AOUT`, `MQ-2 AO`, `MQ-135 AO`) **must** go through a simple two-resistor voltage divider before entering the UNO Q!

---

## 1. Power Distribution (3S Li-ion + Dual Buck Topology)

Use a **3S 18650 Li-ion Battery Pack (11.1V nominal / 12.6V full, with BMS)** and wire 3 parallel power branches behind a main power switch + inline fuse, sharing a **single common `GND` bus**:

1. **Branch A — Motor & Dry-Pump Power (Raw 3S `11.1V–12.6V`):**
   - `VBAT+` → **L298N `12V / VMS` screw terminal**.
   - Place a **470 µF–1000 µF (16V/25V) electrolytic capacitor** directly across the L298N `+12V` and `GND` terminals to absorb motor start/stall voltage spikes.
   - Keep the L298N **`5V_EN` jumper ON** (valid up to ~12.6V), and **leave the L298N `5V` terminal completely disconnected**—never short it to your 5V buck or UNO Q.
   - *(Optional Dry Pump)*: Wire the DC pump + relay COM/NO off `VBAT+` (or 5V buck depending on pump rating), and **keep the water bottle empty** during indoor patrol judging so weight/sloshing does not ruin turning odometry.

2. **Branch B — Buck Converter #1 (`5V / 5A` High-Current Buck, e.g. XL4015):**
   - `VBAT+` → `5V / 5A` Buck Output powers:
     - **UNO Q + USB-C Hub (`5V / 3A`)** via a USB-C PD/power pass-through hub (test untethered boot with your webcam plugged in!).
       - *Alternative:* Feed `VBAT+` (7V–24V allowed) to UNO Q **`VIN`** and use Buck #1 exclusively for the 5V sensors below. Only use `VIN` if you verify the UNO Q cleanly powers your USB-C webcam untethered without undervoltage drops.
     - **MQ-2** `VCC` (~150 mA heater)
     - **MQ-135** `VCC` (~150 mA heater)
     - **Sharp GP2Y1014AU0F DFRobot Adapter** `VCC` (requires steady 5V for IR LED)
     - **HC-SR04 Ultrasonic** `VCC` (5V)

3. **Branch C — `3.3V` Sensor Bus (UNO Q `3V3` pin or Buck Converter #2 set to `3.3V`):**
   - Powers low-current 3.3V devices:
     - **OLED SSD1306** (`0x3C`)
     - **AHT30 Temp/Humidity** (`0x38`)
     - **IR Flame Sensor** (`VCC` at 3.3V)
     - *(Recommended)* **MPU6050 IMU** (`0x68`)
     - *(Optional)* **Servo Motor** (`D9`) should take **5V from Buck #1**, NOT from UNO Q `3V3` or `5V` header pins!

---

## 2. Resistor Voltage Dividers (Mandatory for 5V Sensors → 3.3V UNO Q)

Build these 4 quick resistor dividers on a mini perfboard/breadboard:

| Signal Source (5V Sensor) | Top Resistor (`R1`: Sensor → Pin) | Bottom Resistor (`R2`: Pin → GND) | Output to UNO Q |
| :--- | :---: | :---: | :--- |
| **HC-SR04 `ECHO`** (5V digital) | `1 kΩ` | `2 kΩ` | **~3.33V** → `D11` |
| **Sharp GP2Y1014 `A`** (0–4.5V/5V) | `10 kΩ` | `15 kΩ` | **≤ 3.00V** → `A0` (code multiplies by `1.667`) |
| **MQ-2 `AO`** (0–5V) | `10 kΩ` | `15 kΩ` | **≤ 3.00V** → `A1` (code multiplies by `1.667`) |
| **MQ-135 `AO`** (0–5V) | `10 kΩ` | `15 kΩ` | **≤ 3.00V** → `A2` (code multiplies by `1.667`) |

---

## 3. Arduino UNO Q Complete Pinout Table

> **Hardware Timer Rule on UNO Q:** `D3 & D6` share `TIM3`; `D5 & D11` share `TIM1`; `D9 & D10` share `TIM4`. Both motor PWMs stay on `TIM3` (`500 Hz`), while an optional servo uses `TIM4` (`50 Hz`) so timers never conflict! Do **not** use `D0` or `D1` (`Serial1` is reserved by `arduino-router`).

> **Mechanical Warning — 360° Turret vs. Cable Twist:**
> Never use a continuous-rotation 360° servo with a wired USB webcam or HC-SR04—continuous spinning twists and snaps the USB cable. Instead, mount **both the Webcam and HC-SR04 together on one sturdy metal-gear positional servo (`MG996R` on `D9`, powered from the 5V/5A Buck—not UNO Q 5V!)** panning **`0°–180°`** (or **`0°–270°`**). Your **4 directional IR Flame sensors (North/East/South/West)** cover the full `360°` perimeter and automatically turn the rover body toward any rear/side flame so the camera + ultrasonic lock onto it! *(If you mount a 2nd separate servo for ultrasonic, attach it to `D10` (`TIM4` 50 Hz) and move the 4 IR sensors onto a `PCF8574` / `ADS1115` I²C module on `D20/D21`.)*

| UNO Q Pin | Direction / Type | Connected Module & Pin | Notes |
| :--- | :--- | :--- | :--- |
| **`D2`** | Digital Out | L298N `IN1` | Left motors forward/rev |
| **`D3`** | PWM Out (`TIM3`) | L298N `ENA` | Remove jumper cap on `ENA` |
| **`D4`** | Digital Out | L298N `IN2` | Left motors forward/rev |
| **`D5`** | Digital Out | Sharp GP2Y1014 DFRobot `D` / `ILED` | Pulsed 280 µs every 10 ms |
| **`D6`** | PWM Out (`TIM3`) | L298N `ENB` | Remove jumper cap on `ENB` |
| **`D7`** | Digital Out | L298N `IN3` | Right motors forward/rev |
| **`D8`** | Digital Out | L298N `IN4` | Right motors forward/rev |
| **`D9`** | Servo PWM (`TIM4`) | **Turret Pan Servo (`MG996R`)** | Holds Webcam + HC-SR04 (`Arduino_HardwareServo`, 50 Hz, 5V Buck power) |
| **`D10`** | Digital In (`3.3V`) | **IR Flame — WEST / Left (`DO`)** | Powered at **3.3V** *(or Servo #2 if moving IRs to I²C expander)* |
| **`D11`** | Digital In | HC-SR04 `ECHO` **(via 1k/2k divider)** | **Never direct 5V!** |
| **`D12`** | Digital Out | HC-SR04 `TRIG` | 10 µs trigger pulse |
| **`D13`** | Digital Out | Active Buzzer + Alert LED | Local hazard siren & indicator |
| **`A0`** | Analog In (`3.3V max`) | Sharp GP2Y1014 `A` **(via 10k/15k divider)** | PM2.5 / smoke density |
| **`A1`** | Analog In (`3.3V max`) | MQ-2 `AO` **(via 10k/15k divider)** | Combustible gas / smoke |
| **`A2`** | Analog In (`3.3V max`) | MQ-135 `AO` **(via 10k/15k divider)** | Toxic gas / CO₂ / VOCs |
| **`A3`** | Analog In (`3.3V max`) | **IR Flame — NORTH / Front (`AO`)** | Powered at **3.3V** (analog gives flame intensity) |
| **`A4` (`D14`)** | Analog/Dig In (`3.3V`) | **IR Flame — EAST / Right (`AO`/`DO`)** | Powered at **3.3V** |
| **`A5` (`D15`)** | Analog/Dig In (`3.3V`) | **IR Flame — SOUTH / Back (`AO`/`DO`)** | Powered at **3.3V** |
| **`D20` (`SDA`)** | I²C Data (`3.3V`) | OLED (`0x3C`) + AHT30 (`0x38`) + MPU6050 (`0x68`) + Optional `PCF8574` (`0x20`) | Dedicated UNO Q `Wire` bus |
| **`D21` (`SCL`)** | I²C Clock (`3.3V`) | OLED (`0x3C`) + AHT30 (`0x38`) + MPU6050 (`0x68`) + Optional `PCF8574` (`0x20`) | Pull-ups already on breakouts |
| **Optional `PCF8574` (`0x20`)** | I²C Expander | `P0` = Pump/Suppression Relay (`LOW` active), `P1` = Hardware E-Stop / Pause switch (`P1` → `GND`) | Keeps `D0`/`D1` free for `arduino-router` |
| **`USB-C`** | USB Host + PD | Powered USB-C Hub → **USB Webcam** | Streams live MJPEG (`/api/video_feed`) + Edge Impulse |

### L298N 4WD Motor Channel Pairing
* **Left Front + Left Rear Motors** wired in **parallel** → L298N `OUT1` & `OUT2`.
* **Right Front + Right Rear Motors** wired in **parallel** → L298N `OUT3` & `OUT4`.

---

## 4. Arduino UNO R4 WiFi Desk Beacon Wiring

The **UNO R4 WiFi** has a built-in **12×8 LED Matrix** and native Wi-Fi (`WiFiS3`), making it an ultra-clean emergency desk beacon:

| UNO R4 WiFi Pin | Connected Component | Notes |
| :--- | :--- | :--- |
| **`A4` (`SDA`)** | SSD1306 OLED `SDA` | Hardware `Wire` I²C bus (`0x3C`) |
| **`A5` (`SCL`)** | SSD1306 OLED `SCL` | Hardware `Wire` I²C bus |
| **`5V` & `GND`** | OLED `VCC/GND` & Active/Passive Buzzer `-` | Powered via USB-C cable or 5V adapter |
| **`D8`** | Buzzer `+` (Siren) | Uses `tone()` sweep or active pulse |
| **`D2`** | Pushbutton → `GND` | `INPUT_PULLUP`: short press silences siren / long press triggers test alarm |
| **Built-in Matrix** | Onboard 12×8 Red LEDs | Scrolls `"FIRE!"` / flashes hazard emblem automatically |

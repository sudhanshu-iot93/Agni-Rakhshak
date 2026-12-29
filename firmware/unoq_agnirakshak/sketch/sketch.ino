/*
 * Project AgniRakshak (GITACVPS004) - Arduino UNO Q Production MCU Firmware
 * Target: STM32U585 (arduino:zephyr:unoq)
 *
 * AUTONOMOUS PRODUCTION FEATURES:
 * - Zero-Touch Boot: 4-second sensor warmup -> automatic autonomous patrol (MODE_PATROL)
 * - Smooth Trapezoidal PWM Ramping: eliminates jerky starts/reversals & power brownouts
 * - Proportional Obstacle Slowdown + 3-Sector Turret Clearance + Corner Anti-Trap Escape
 * - 4-Way 360° IR Flame Perimeter (N=A3, E=A4, S=A5, W=D10) with active flame-lock turn
 * - Deterministic Sharp GP2Y1014 (280us pulse), non-blocking AHT30 (0x38), optional MPU6050 (0x68), OLED (0x3C)
 * - RouterBridge RPC synchronization with Linux MPU (Python Edge Impulse + FastAPI)
 */

#include <Arduino_RouterBridge.h>
#include <Arduino_HardwareServo.h>
#include <Wire.h>
#include "OledWireMini.h"
#include <math.h>

// -------------------- Pin Map --------------------
const int PIN_ENA = 3;   // TIM3 PWM
const int PIN_IN1 = 2;
const int PIN_IN2 = 4;
const int PIN_ENB = 6;   // TIM3 PWM
const int PIN_IN3 = 7;
const int PIN_IN4 = 8;

const int PIN_TURRET_SERVO = 9;  // TIM4 50Hz HardwareServo (Webcam + HC-SR04)
const int PIN_SHARP_ILED   = 5;  // DFRobot GP2Y1014 'D'/ILED control
const int PIN_US_ECHO      = 11; // HC-SR04 ECHO (via 1k/2k divider)
const int PIN_US_TRIG      = 12; // HC-SR04 TRIG
const int PIN_BUZZER_LED   = 13; // Local Alert Buzzer + LED

// Analog & 4-Way IR Flame Inputs (All 3.3V max!)
const int PIN_ADC_SHARP  = A0;   // Sharp PM2.5 (10k/15k divider -> scale 1.6667x)
const int PIN_ADC_MQ2    = A1;   // MQ-2 Gas/Smoke (10k/15k divider -> scale 1.6667x)
const int PIN_ADC_MQ135  = A2;   // MQ-135 Air Quality (10k/15k divider -> scale 1.6667x)
const int PIN_IR_NORTH   = A3;   // Front IR Flame (Analog AO at 3.3V)
const int PIN_IR_EAST    = A4;   // Right IR Flame (Analog AO or Digital DO at 3.3V)
const int PIN_IR_SOUTH   = A5;   // Back IR Flame (Analog AO or Digital DO at 3.3V)
const int PIN_IR_WEST    = 10;   // Left IR Flame (Digital DO at 3.3V; active LOW on LM393)

const bool IR_ACTIVE_LOW = true;

// -------------------- Constants & Tuning --------------------
const float VREF = 3.3f;
const float ADC_MAX = 4095.0f;
const float DIVIDER_5V_SCALE = 1.6667f;

const uint8_t OLED_ADDR     = 0x3C;
const uint8_t AHT30_ADDR    = 0x38;
const uint8_t MPU6050_ADDR  = 0x68;
const uint8_t MLX90614_ADDR = 0x5A;
const uint8_t PCF8574_ADDR  = 0x20; // Optional I2C relay expander (P0 = Water Pump / Suppression Relay)

// Optional Quadrature/Optical Wheel Encoders (0 = odometry/IMU, 1 = wire FC-03 encoders on A4/A5 or spare pins)
#define USE_WHEEL_ENCODERS 0
const float ENC_TICKS_PER_METER = 320.0f;

const unsigned long WARMUP_DURATION_MS = 4000UL;
const float OBSTACLE_SLOW_CM = 68.0f;
const float OBSTACLE_STOP_CM = 24.0f;
const int MAX_OPEN_PWM = 185;
const int CRUISE_PWM   = 155;
const int SLOW_PWM     = 105;
const int TURN_PWM     = 155;
const int PWM_RAMP_STEP = 14; // Responsive smooth trapezoidal ramp per 20ms

const float PATROL_SPEED_MPS = 0.23f;
const float TURN_RATE_DPS    = 78.0f;

// -------------------- Operating Modes --------------------
enum RoverMode {
  MODE_IDLE = 0,
  MODE_PATROL = 1,
  MODE_MANUAL = 2,
  MODE_VERIFY = 3,
  MODE_ALERT = 4,
  MODE_WARMUP = 5,
  MODE_RETURN_HOME = 6,
  MODE_SUPPRESS = 7
};

volatile int currentMode = MODE_WARMUP;
volatile bool alertActive = false;
volatile int alertLevel = 0;

// -------------------- Hardware State --------------------
OledWireMini oled;
HardwareServo turretServo;

bool oledAvailable = false;
bool ahtAvailable = false;
bool mpuAvailable = false;
bool mlxAvailable = false;
bool inaAvailable = false;
bool pcfAvailable = false;
bool usAlive = false;
bool batteryLow = false;
bool pumpRelayed = false;
uint16_t sensorFaultMask = 0; // b0=IR_N, b1=IR_E, b2=IR_S, b3=IR_W, b4=PM25, b5=MQ2, b6=MQ135, b7=US
bool irConnected[3] = {true, true, true};
unsigned long suppressStartedMs = 0;
int motorTrimPwm = 0;      // Optional chassis L/R bias calibration (-40..+40 PWM)
int speedScalePct = 100;   // Adaptive speed scalar (60..125%, throttled on smolder)
float lastYawRateDps = 0.0f;
float arenaMaxX = 4.0f;
float arenaMaxY = 3.0f;

int targetLeftPwm = 0;
int targetRightPwm = 0;
int activeLeftPwm = 0;
int activeRightPwm = 0;
int cmdLeftPwm = 0;
int cmdRightPwm = 0;

// Turret pan state (0..180 deg, 90 = straight ahead)
int turretAngle = 90;
int turretTargetAngle = 90;
int turretSweepDir = 1;
bool autoSweepEnabled = true;

// Navigation, Dynamic Arena Waypoints & Anti-Trap / Stall State
float PATROL_WAYPOINTS[6][2] = {
  {1.0f, 0.75f},
  {3.0f, 0.75f},
  {3.0f, 2.25f},
  {1.0f, 2.25f},
  {1.0f, 0.75f},
  {3.0f, 0.75f}
};
int numWaypoints = 4;
int currentWaypoint = 1;
unsigned long waypointStartMs = 0;

unsigned long bootMs = 0;
unsigned long avoidUntilMs = 0;
int avoidPhase = 0; // 0 = cruise, 1 = backup, 2 = turn, 3 = wheel-stuck wiggle
int avoidTurnDir = 1;
unsigned long lastAvoidStartMs = 0;
int consecutiveAvoids = 0;

unsigned long stuckSinceMs = 0;
float stuckRefUs = 120.0f;
float stuckRefYaw = 0.0f;

float visionOffsetX = -9.0f; // [-1.0..+1.0] horizontal flame offset from UNO Q AI, -9.0 = inactive
unsigned long lastVisionOffMs = 0;
bool cleanAirCalm = false;
unsigned long lastDriftAdaptMs = 0;

volatile long encLeftTicks = 0;
volatile long encRightTicks = 0;
long prevEncLeft = 0;
long prevEncRight = 0;

unsigned long seekTurnUntilMs = 0;
int seekTurnPwm = 0;

// Sensor telemetry & adaptive warmup baselines
float sharpDustUgm3 = 0.0f;
float sharpRawV = 0.55f;
float mq2RawV = 0.85f;
float mq135RawV = 0.85f;
float mq2BaseV = 0.85f;
float mq135BaseV = 0.85f;
float flameN = 0.0f;
float flameE = 0.0f;
float flameS = 0.0f;
float flameW = 0.0f;
float flameMax = 0.0f;
char flameDirChar = 'N';
float ahtTempC = 26.0f;
float ahtHumidity = 50.0f;
float objTempC = -99.0f; // Optional MLX90614 non-contact hotspot temp
float ultrasonicCm = 120.0f;
float usLeftCm = 120.0f;
float usCenterCm = 120.0f;
float usRightCm = 120.0f;
float sonarBins[7] = {120.0f, 120.0f, 120.0f, 120.0f, 120.0f, 120.0f, 120.0f};

// Pose / Localization
float poseX = 0.50f;
float poseY = 0.50f;
float poseYawDeg = 0.0f;
float gyroZBias = 0.0f;

// Timing trackers
unsigned long lastSharpMs = 0;
unsigned long lastAnalogMs = 0;
unsigned long lastUsMs = 0;
unsigned long lastServoMs = 0;
unsigned long lastRampMs = 0;
unsigned long lastOdomMs = 0;
unsigned long lastOledMs = 0;
unsigned long lastAhtTriggerMs = 0;
unsigned long lastBridgePingMs = 0;
unsigned long lastFaultProbeMs = 0;
unsigned long lastManualCmdMs = 0;
unsigned long chimeUntilMs = 0;
unsigned long lastPcfPollMs = 0;
bool ahtWaitingConversion = false;
bool readyBeepDone = false;
bool estopLatched = false;
bool prevEstopBtnDown = false;
int invertLeft = 1;
int invertRight = 1;
char lanIpStr[24] = "no-net";

// -------------------- Helper: Smooth Ramped L298N Drive --------------------
void writeMotorPins(int leftPwm, int rightPwm) {
  leftPwm = constrain(leftPwm * invertLeft, -255, 255);
  rightPwm = constrain(rightPwm * invertRight, -255, 255);

  if (leftPwm > 0) {
    digitalWrite(PIN_IN1, HIGH);
    digitalWrite(PIN_IN2, LOW);
    analogWrite(PIN_ENA, leftPwm);
  } else if (leftPwm < 0) {
    digitalWrite(PIN_IN1, LOW);
    digitalWrite(PIN_IN2, HIGH);
    analogWrite(PIN_ENA, -leftPwm);
  } else {
    digitalWrite(PIN_IN1, LOW);
    digitalWrite(PIN_IN2, LOW);
    analogWrite(PIN_ENA, 0);
  }

  if (rightPwm > 0) {
    digitalWrite(PIN_IN3, HIGH);
    digitalWrite(PIN_IN4, LOW);
    analogWrite(PIN_ENB, rightPwm);
  } else if (rightPwm < 0) {
    digitalWrite(PIN_IN3, LOW);
    digitalWrite(PIN_IN4, HIGH);
    analogWrite(PIN_ENB, -rightPwm);
  } else {
    digitalWrite(PIN_IN3, LOW);
    digitalWrite(PIN_IN4, LOW);
    analogWrite(PIN_ENB, 0);
  }
}

int stepToward(int current, int target, int maxStep) {
  if (current < target) {
    // Pass cleanly through 0 before reversing direction
    if (current < 0 && target > 0) return min(0, current + maxStep);
    return min(target, current + maxStep);
  }
  if (current > target) {
    if (current > 0 && target < 0) return max(0, current - maxStep);
    return max(target, current - maxStep);
  }
  return current;
}

void updateMotorRamping(unsigned long now) {
  if (now - lastRampMs < 20) return;
  lastRampMs = now;
  activeLeftPwm = stepToward(activeLeftPwm, targetLeftPwm, PWM_RAMP_STEP);
  activeRightPwm = stepToward(activeRightPwm, targetRightPwm, PWM_RAMP_STEP);
  writeMotorPins(activeLeftPwm, activeRightPwm);
}

// -------------------- Helper: I2C Probes & Sensors --------------------
bool checkI2CDevice(uint8_t addr) {
  Wire.beginTransmission(addr);
  return (Wire.endTransmission() == 0);
}

void initMPU6050() {
  if (!checkI2CDevice(MPU6050_ADDR)) {
    mpuAvailable = false;
    return;
  }
  mpuAvailable = true;
  Wire.beginTransmission(MPU6050_ADDR);
  Wire.write(0x6B);
  Wire.write(0x00);
  Wire.endTransmission();

  long sumZ = 0;
  for (int i = 0; i < 200; i++) {
    Wire.beginTransmission(MPU6050_ADDR);
    Wire.write(0x47);
    Wire.endTransmission(false);
    Wire.requestFrom(MPU6050_ADDR, (uint8_t)2);
    if (Wire.available() == 2) {
      int16_t gz = (Wire.read() << 8) | Wire.read();
      sumZ += gz;
    }
    delay(3);
  }
  gyroZBias = sumZ / 200.0f;
}

float readMPU6050YawRateDps() {
  if (!mpuAvailable) {
    lastYawRateDps = 0.0f;
    return 0.0f;
  }
  Wire.beginTransmission(MPU6050_ADDR);
  Wire.write(0x47);
  Wire.endTransmission(false);
  Wire.requestFrom(MPU6050_ADDR, (uint8_t)2);
  if (Wire.available() == 2) {
    int16_t gz = (Wire.read() << 8) | Wire.read();
    float dps = (gz - gyroZBias) / 131.0f;
    if (fabs(dps) < 0.8f) dps = 0.0f;
    lastYawRateDps = dps;
    return dps;
  }
  return lastYawRateDps;
}

void initAHT30() {
  ahtAvailable = checkI2CDevice(AHT30_ADDR);
  if (!ahtAvailable) return;
  Wire.beginTransmission(AHT30_ADDR);
  Wire.write(0xBE);
  Wire.write(0x08);
  Wire.write(0x00);
  Wire.endTransmission();
  delay(20);
}

void updateAHT30NonBlocking(unsigned long now) {
  if (!ahtAvailable) return;
  if (!ahtWaitingConversion) {
    if (now - lastAhtTriggerMs >= 1500) {
      Wire.beginTransmission(AHT30_ADDR);
      Wire.write(0xAC);
      Wire.write(0x33);
      Wire.write(0x00);
      Wire.endTransmission();
      lastAhtTriggerMs = now;
      ahtWaitingConversion = true;
    }
  } else if (now - lastAhtTriggerMs >= 85) {
    Wire.requestFrom(AHT30_ADDR, (uint8_t)6);
    if (Wire.available() == 6) {
      uint8_t b0 = Wire.read();
      uint8_t b1 = Wire.read();
      uint8_t b2 = Wire.read();
      uint8_t b3 = Wire.read();
      uint8_t b4 = Wire.read();
      uint8_t b5 = Wire.read();
      if ((b0 & 0x80) == 0) {
        uint32_t rawHum = ((uint32_t)b1 << 12) | ((uint32_t)b2 << 4) | ((b3 >> 4) & 0x0F);
        uint32_t rawTmp = (((uint32_t)b3 & 0x0F) << 16) | ((uint32_t)b4 << 8) | (uint32_t)b5;
        ahtHumidity = ((float)rawHum / 1048576.0f) * 100.0f;
        ahtTempC    = ((float)rawTmp / 1048576.0f) * 200.0f - 50.0f;
      }
    }
    ahtWaitingConversion = false;
  }
}

// -------------------- Helper: Sharp GP2Y1014AU0F 10ms Pulse --------------------
void sampleSharpDust(unsigned long now) {
  if (now - lastSharpMs < 10) return;
  lastSharpMs = now;

  digitalWrite(PIN_SHARP_ILED, LOW);
  delayMicroseconds(280);
  int raw = analogRead(PIN_ADC_SHARP);
  delayMicroseconds(40);
  digitalWrite(PIN_SHARP_ILED, HIGH);

  float vAdc = (raw / ADC_MAX) * VREF;
  float vSensor = vAdc * DIVIDER_5V_SCALE;
  sharpRawV = 0.85f * sharpRawV + 0.15f * vSensor;

  float ugm3 = (170.0f * sharpRawV) - 85.0f;
  if (ugm3 < 0.0f) ugm3 = 0.0f;
  sharpDustUgm3 = ugm3;
  if (vSensor < 0.04f || vSensor > 4.95f) sensorFaultMask |= (1 << 4);
  else sensorFaultMask &= ~(1 << 4);
}

bool isAnalogPinOpen(int pin) {
  pinMode(pin, INPUT);
  delayMicroseconds(120);
  int rFloat = analogRead(pin);
  pinMode(pin, INPUT_PULLUP);
  delayMicroseconds(200);
  int rPullup = analogRead(pin);
  pinMode(pin, INPUT);
  return (rFloat < 1800 && (rPullup - rFloat) > 1400);
}

float readAnalogFlameNorm(int pin, int chIdx) {
  if (!irConnected[chIdx]) return 0.0f;
  float v = (analogRead(pin) / ADC_MAX) * VREF;
  float norm = IR_ACTIVE_LOW ? ((VREF - v) / VREF) : (v / VREF);
  return constrain(norm, 0.0f, 1.0f);
}

// -------------------- Helper: Analog & 4-Way IR Sensors --------------------
void sampleAnalogAndIR(unsigned long now) {
  if (now - lastAnalogMs < 100) return;
  lastAnalogMs = now;

  float vMq2 = (analogRead(PIN_ADC_MQ2) / ADC_MAX) * VREF * DIVIDER_5V_SCALE;
  float vMq135 = (analogRead(PIN_ADC_MQ135) / ADC_MAX) * VREF * DIVIDER_5V_SCALE;
  mq2RawV = 0.75f * mq2RawV + 0.25f * vMq2;
  mq135RawV = 0.75f * mq135RawV + 0.25f * vMq135;

  if (vMq2 < 0.05f || vMq2 > 4.92f) sensorFaultMask |= (1 << 5);
  else sensorFaultMask &= ~(1 << 5);
  if (vMq135 < 0.05f || vMq135 > 4.92f) sensorFaultMask |= (1 << 6);
  else sensorFaultMask &= ~(1 << 6);
  if (!usAlive && (now - bootMs) > 3500UL) sensorFaultMask |= (1 << 7);
  else sensorFaultMask &= ~(1 << 7);

  // Adapt ambient clean-air baselines during WARMUP or slow clean-air drift re-zeroing
  if (currentMode == MODE_WARMUP) {
    mq2BaseV = 0.85f * mq2BaseV + 0.15f * mq2RawV;
    mq135BaseV = 0.85f * mq135BaseV + 0.15f * mq135RawV;
  } else if (cleanAirCalm && (now - lastDriftAdaptMs >= 5000UL)) {
    lastDriftAdaptMs = now;
    if (fabs(mq2RawV - mq2BaseV) < 0.18f) mq2BaseV = 0.985f * mq2BaseV + 0.015f * mq2RawV;
    if (fabs(mq135RawV - mq135BaseV) < 0.18f) mq135BaseV = 0.985f * mq135BaseV + 0.015f * mq135RawV;
  }

  // Periodic loose-wire / hot-plug verification for N/E/S analog IR pins
  if (now - lastFaultProbeMs >= 2000UL) {
    lastFaultProbeMs = now;
    const int irPins[3] = {PIN_IR_NORTH, PIN_IR_EAST, PIN_IR_SOUTH};
    for (int ch = 0; ch < 3; ch++) {
      bool openPin = isAnalogPinOpen(irPins[ch]);
      irConnected[ch] = !openPin;
      if (openPin) sensorFaultMask |= (1 << ch);
      else sensorFaultMask &= ~(1 << ch);
    }
  }

  flameN = 0.65f * flameN + 0.35f * readAnalogFlameNorm(PIN_IR_NORTH, 0);
  flameE = 0.65f * flameE + 0.35f * readAnalogFlameNorm(PIN_IR_EAST, 1);
  flameS = 0.65f * flameS + 0.35f * readAnalogFlameNorm(PIN_IR_SOUTH, 2);

  bool westTrig = (digitalRead(PIN_IR_WEST) == (IR_ACTIVE_LOW ? LOW : HIGH));
  flameW = 0.65f * flameW + 0.35f * (westTrig ? 0.85f : 0.0f);

  flameMax = flameN;
  flameDirChar = 'N';
  if (flameE > flameMax) { flameMax = flameE; flameDirChar = 'E'; }
  if (flameS > flameMax) { flameMax = flameS; flameDirChar = 'S'; }
  if (flameW > flameMax) { flameMax = flameW; flameDirChar = 'W'; }
}

// -------------------- Helper: Turret Pan Servo + Ultrasonic Scan --------------------
void updateTurretAndUltrasonic(unsigned long now) {
  if (now - lastServoMs >= 35) {
    lastServoMs = now;
    if (autoSweepEnabled && (currentMode == MODE_PATROL || currentMode == MODE_WARMUP)) {
      turretAngle += 3 * turretSweepDir; // smooth steady scan
      if (turretAngle >= 145) { turretAngle = 145; turretSweepDir = -1; }
      if (turretAngle <= 35)  { turretAngle = 35;  turretSweepDir = 1; }
      turretServo.write(turretAngle);
    } else {
      if (turretAngle < turretTargetAngle) turretAngle = min(turretTargetAngle, turretAngle + 4);
      else if (turretAngle > turretTargetAngle) turretAngle = max(turretTargetAngle, turretAngle - 4);
      turretServo.write(turretAngle);
    }
  }

  if (now - lastUsMs < 75) return;
  lastUsMs = now;

  // Deterministic bounded ultrasonic pulse capture (avoids arduino:zephyr 1.0.0 pulseIn ms/us bug)
  digitalWrite(PIN_US_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_US_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_US_TRIG, LOW);

  unsigned long waitStart = micros();
  bool gotEcho = true;
  while (digitalRead(PIN_US_ECHO) == LOW) {
    if ((micros() - waitStart) > 2500UL) {
      gotEcho = false;
      break;
    }
  }

  unsigned long dur = 0;
  if (gotEcho) {
    unsigned long echoStart = micros();
    while (digitalRead(PIN_US_ECHO) == HIGH) {
      if ((micros() - echoStart) > 20000UL) {
        gotEcho = false;
        break;
      }
    }
    if (gotEcho) {
      dur = micros() - echoStart;
    }
  }

  if (dur >= 115UL && dur <= 20000UL) {
    usAlive = true;
    float cm = constrain((dur * 0.0343f) * 0.5f, 2.0f, 340.0f);
    ultrasonicCm = 0.65f * ultrasonicCm + 0.35f * cm;
    if (turretAngle < 70) usRightCm = ultrasonicCm;
    else if (turretAngle > 110) usLeftCm = ultrasonicCm;
    else usCenterCm = ultrasonicCm;

    int binIdx = constrain((turretAngle - 35) / 16, 0, 6);
    sonarBins[binIdx] = cm;
  }

  if (mlxAvailable) {
    Wire.beginTransmission(MLX90614_ADDR);
    Wire.write(0x07); // TOBJ1 register
    Wire.endTransmission(false);
    Wire.requestFrom(MLX90614_ADDR, (uint8_t)3);
    if (Wire.available() >= 2) {
      uint16_t raw = Wire.read() | ((uint16_t)Wire.read() << 8);
      if (Wire.available() > 0) Wire.read(); // PEC byte
      objTempC = (raw * 0.02f) - 273.15f;
    }
  }
}

// -------------------- Helper: Pose Odometry --------------------
void updateOdometry(unsigned long now) {
  if (lastOdomMs == 0) {
    lastOdomMs = now;
    return;
  }
  float dt = (now - lastOdomMs) / 1000.0f;
  if (dt < 0.04f) return;
  lastOdomMs = now;

  if (mpuAvailable) {
    poseYawDeg += readMPU6050YawRateDps() * dt;
  } else {
    float diffNorm = (activeRightPwm - activeLeftPwm) / 255.0f;
    poseYawDeg += diffNorm * TURN_RATE_DPS * dt;
  }
  while (poseYawDeg > 180.0f) poseYawDeg -= 360.0f;
  while (poseYawDeg < -180.0f) poseYawDeg += 360.0f;

  float dist = 0.0f;
#if USE_WHEEL_ENCODERS
  long dL = encLeftTicks - prevEncLeft;
  long dR = encRightTicks - prevEncRight;
  prevEncLeft = encLeftTicks;
  prevEncRight = encRightTicks;
  dist = ((dL + dR) * 0.5f) / ENC_TICKS_PER_METER;
#else
  float avgNorm = ((activeLeftPwm + activeRightPwm) * 0.5f) / 255.0f;
  dist = avgNorm * PATROL_SPEED_MPS * dt;
#endif
  float rad = poseYawDeg * (PI / 180.0f);
  poseX = constrain(poseX + dist * cosf(rad), 0.0f, arenaMaxX);
  poseY = constrain(poseY + dist * sinf(rad), 0.0f, arenaMaxY);
}

// -------------------- Helper: Autonomous Patrol + Smooth Anti-Trap --------------------
void updateNavigation(unsigned long now) {
  // Zero-touch automatic transition from WARMUP -> PATROL
  if (currentMode == MODE_WARMUP) {
    targetLeftPwm = 0;
    targetRightPwm = 0;
    if (now - bootMs >= WARMUP_DURATION_MS) {
      currentMode = MODE_PATROL;
      waypointStartMs = now;
      if (!readyBeepDone) {
        readyBeepDone = true;
        chimeUntilMs = now + 180UL;
      }
    }
    return;
  }

  if (currentMode == MODE_IDLE || currentMode == MODE_ALERT || batteryLow || estopLatched) {
    targetLeftPwm = 0;
    targetRightPwm = 0;
    return;
  }

  if (currentMode == MODE_SUPPRESS) {
    autoSweepEnabled = false;
    turretTargetAngle = (((now / 320UL) % 2UL) == 0UL) ? 75 : 105;
    float frontDist = min(ultrasonicCm, usCenterCm);
    if (frontDist > 48.0f && frontDist < 260.0f) {
      targetLeftPwm = 80;
      targetRightPwm = 80;
    } else {
      targetLeftPwm = 0;
      targetRightPwm = 0;
    }
    if (suppressStartedMs > 0 && (now - suppressStartedMs) >= 3800UL) {
      rpc_set_pump(0);
      currentMode = MODE_ALERT;
      suppressStartedMs = 0;
    }
    return;
  }

  if (currentMode == MODE_VERIFY) {
    // Closed-loop 4-way IR + long-range Edge Impulse visual servo centering + 42 cm standoff
    bool visActive = (lastVisionOffMs > 0 && (now - lastVisionOffMs) < 900UL && fabs(visionOffsetX) <= 1.0f);
    if (flameS > flameN + 0.14f && flameS >= 0.32f) {
      turretTargetAngle = 90;
      targetLeftPwm = TURN_PWM;
      targetRightPwm = -TURN_PWM;
      return;
    }
    float lrErr = flameE - flameW;
    if (fabs(lrErr) > 0.08f && flameMax >= 0.30f) {
      turretTargetAngle = 90;
      int turnCmd = constrain((int)(lrErr * 175.0f), -TURN_PWM, TURN_PWM);
      if (abs(turnCmd) < 85) turnCmd = (turnCmd >= 0) ? 85 : -85;
      targetLeftPwm = turnCmd;
      targetRightPwm = -turnCmd;
      return;
    }
    if (visActive && fabs(visionOffsetX) > 0.12f) {
      turretTargetAngle = constrain(90 - (int)(visionOffsetX * 32.0f), 45, 135);
      int turnCmd = constrain((int)(visionOffsetX * 145.0f), -135, 135);
      if (abs(turnCmd) < 75) turnCmd = (turnCmd >= 0) ? 75 : -75;
      targetLeftPwm = turnCmd;
      targetRightPwm = -turnCmd;
      return;
    }
    turretTargetAngle = 90;
    float frontDist = min(ultrasonicCm, usCenterCm);
    if ((flameN >= 0.35f || visActive) && frontDist > 44.0f && frontDist < 260.0f) {
      targetLeftPwm = 95;
      targetRightPwm = 95;
    } else {
      targetLeftPwm = 0;
      targetRightPwm = 0;
    }
    return;
  }

  if (currentMode == MODE_MANUAL) {
    // Safety 900ms deadman watchdog prevents runaway if Wi-Fi drops during manual drive
    if (lastManualCmdMs == 0 || (now - lastManualCmdMs) > 900UL) {
      targetLeftPwm = 0;
      targetRightPwm = 0;
    } else if (usAlive && usCenterCm < 16.0f && cmdLeftPwm > 0 && cmdRightPwm > 0) {
      targetLeftPwm = 0;
      targetRightPwm = 0;
    } else {
      targetLeftPwm = cmdLeftPwm;
      targetRightPwm = cmdRightPwm;
    }
    return;
  }

  // MODE_PATROL or MODE_RETURN_HOME: Continuous sonar gap-seeking + PD gyro heading + stall reflex
  float nearestFront = min(ultrasonicCm, usCenterCm);

  // Wheel-stuck detection when driving strongly against an obstacle or floor mat
  if (avoidPhase == 0 && (abs(activeLeftPwm) + abs(activeRightPwm)) > 200 && (mpuAvailable || (usAlive && nearestFront < 48.0f))) {
    if (stuckSinceMs == 0) {
      stuckSinceMs = now;
      stuckRefUs = nearestFront;
      stuckRefYaw = poseYawDeg;
    } else if (now - stuckSinceMs >= 1800UL) {
      bool noUsProgress = (!usAlive) || (fabs(nearestFront - stuckRefUs) < 2.2f);
      bool noGyroProgress = (!mpuAvailable) || (fabs(poseYawDeg - stuckRefYaw) < 3.5f);
      if (noUsProgress && noGyroProgress) {
        avoidPhase = 3;
        avoidUntilMs = now + 440;
        avoidTurnDir = (usLeftCm >= usRightCm) ? -1 : 1;
        stuckSinceMs = 0;
        targetLeftPwm = -150;
        targetRightPwm = -105;
        return;
      }
      stuckSinceMs = now;
      stuckRefUs = nearestFront;
      stuckRefYaw = poseYawDeg;
    }
  } else {
    stuckSinceMs = 0;
  }

  if (avoidPhase == 0) {
    if (nearestFront < OBSTACLE_STOP_CM) {
      if (now - lastAvoidStartMs < 7000UL) consecutiveAvoids++;
      else consecutiveAvoids = 1;
      lastAvoidStartMs = now;

      avoidPhase = 1;
      avoidUntilMs = now + (consecutiveAvoids >= 3 ? 480 : 320);
      float rightAvg = (sonarBins[0] + sonarBins[1] + sonarBins[2]) / 3.0f;
      float leftAvg = (sonarBins[4] + sonarBins[5] + sonarBins[6]) / 3.0f;
      avoidTurnDir = (leftAvg >= rightAvg) ? -1 : 1;
      targetLeftPwm = -135;
      targetRightPwm = -135;
    } else {
      float goalX = PATROL_WAYPOINTS[currentWaypoint][0];
      float goalY = PATROL_WAYPOINTS[currentWaypoint][1];
      float dx = goalX - poseX;
      float dy = goalY - poseY;
      float dist = sqrtf(dx * dx + dy * dy);
      if (currentMode == MODE_RETURN_HOME && dist < 0.25f) {
        if (currentWaypoint + 1 < numWaypoints) {
          currentWaypoint++;
          waypointStartMs = now;
          goalX = PATROL_WAYPOINTS[currentWaypoint][0];
          goalY = PATROL_WAYPOINTS[currentWaypoint][1];
          dx = goalX - poseX;
          dy = goalY - poseY;
        } else {
          currentMode = MODE_IDLE;
          targetLeftPwm = 0;
          targetRightPwm = 0;
          return;
        }
      }
      if (currentMode == MODE_PATROL && (dist < 0.28f || (waypointStartMs > 0 && now - waypointStartMs > 22000UL))) {
        currentWaypoint = (currentWaypoint + 1) % max(1, numWaypoints);
        waypointStartMs = now;
        dx = PATROL_WAYPOINTS[currentWaypoint][0] - poseX;
        dy = PATROL_WAYPOINTS[currentWaypoint][1] - poseY;
      }

      float targetYaw = atan2f(dy, dx) * (180.0f / PI);
      float err = targetYaw - poseYawDeg;
      while (err > 180.0f) err -= 360.0f;
      while (err < -180.0f) err += 360.0f;

      // Adaptive cruise speed scaling: accelerate in wide open stretches, throttle in clutter/smolder
      float openCenter = min(sonarBins[2], min(sonarBins[3], sonarBins[4]));
      int nominalSpd = (nearestFront < OBSTACLE_SLOW_CM)
        ? SLOW_PWM
        : ((openCenter >= 105.0f && fabs(err) < 22.0f) ? MAX_OPEN_PWM : CRUISE_PWM);
      int baseSpd = constrain((nominalSpd * speedScalePct) / 100, 75, 200);

      // Continuous Vector Gap-Seeking across 7 sonar sectors (bin 0..2=Right, 4..6=Left)
      float gapPull = 0.0f;
      if (nearestFront < OBSTACLE_SLOW_CM || min(usLeftCm, usRightCm) < 42.0f) {
        static const float binWeights[7] = {-1.0f, -0.68f, -0.35f, 0.0f, 0.35f, 0.68f, 1.0f};
        float num = 0.0f, den = 0.01f;
        for (int b = 0; b < 7; b++) {
          float freeClamped = constrain(sonarBins[b], 15.0f, 140.0f);
          num += freeClamped * binWeights[b];
          den += freeClamped;
        }
        gapPull = (num / den) * 110.0f; // +ve steers left toward open left gap
      }

      // PD Gyro-damped heading + continuous sonar gap vector
      float pdSteer = (0.90f * err) - (mpuAvailable ? 0.16f * lastYawRateDps : 0.0f) + gapPull;
      int steer = constrain((int)pdSteer, -78, 78);
      targetLeftPwm = constrain(baseSpd - steer + motorTrimPwm, -220, 220);
      targetRightPwm = constrain(baseSpd + steer - motorTrimPwm, -220, 220);
    }
  } else if (avoidPhase == 1) {
    targetLeftPwm = -135;
    targetRightPwm = -135;
    if (now >= avoidUntilMs) {
      avoidPhase = 2;
      unsigned long turnDuration = (consecutiveAvoids >= 3) ? 880 : 520;
      if (consecutiveAvoids >= 3) consecutiveAvoids = 0;
      avoidUntilMs = now + turnDuration;
    }
  } else if (avoidPhase == 2) {
    int spd = TURN_PWM * avoidTurnDir;
    targetLeftPwm = spd;
    targetRightPwm = -spd;
    if (now >= avoidUntilMs) avoidPhase = 0;
  } else if (avoidPhase == 3) {
    targetLeftPwm = -150;
    targetRightPwm = -95;
    if (now >= avoidUntilMs) {
      avoidPhase = 2;
      avoidUntilMs = now + 460;
    }
  }
}

// -------------------- Helper: OLED Display --------------------
void updateOLED(unsigned long now) {
  if (!oledAvailable || now - lastOledMs < 400) return;
  lastOledMs = now;

  const char* modeStr = "IDLE";
  if (currentMode == MODE_WARMUP) modeStr = "WARMUP";
  else if (currentMode == MODE_PATROL) modeStr = "AUTO-PATROL";
  else if (currentMode == MODE_MANUAL) modeStr = "MANUAL";
  else if (currentMode == MODE_VERIFY) modeStr = "VERIFYING";
  else if (currentMode == MODE_ALERT) modeStr = "FIRE ALERT!";
  else if (currentMode == MODE_RETURN_HOME) modeStr = "RETURN HOME";
  else if (currentMode == MODE_SUPPRESS) modeStr = "SUPPRESSING";

  bool mpuBridgeOk = (lastBridgePingMs > 0 && (now - lastBridgePingMs) < 5000UL);
  char line[24];
  oled.clear();

  snprintf(line, sizeof(line), " AGNI [%s]", modeStr);
  oled.drawLine(0, line, true);

  snprintf(line, sizeof(line), "POS:%.1f,%.1f PAN:%d", poseX, poseY, turretAngle);
  oled.drawLine(1, line);

  snprintf(line, sizeof(line), "US:%dcm IR[%c]:%d%%", (int)ultrasonicCm, flameDirChar, (int)(flameMax * 100.0f));
  oled.drawLine(2, line);

  snprintf(line, sizeof(line), "PM:%d TMP:%.1fC", (int)sharpDustUgm3, ahtTempC);
  oled.drawLine(3, line);

  snprintf(line, sizeof(line), "MQ2:%.2fV H:%d%%", mq2RawV, (int)ahtHumidity);
  oled.drawLine(4, line);

  snprintf(line, sizeof(line), "IMU:%s MPU:%s", mpuAvailable ? "OK" : "EST", mpuBridgeOk ? "OK" : "--");
  oled.drawLine(5, line);

  snprintf(line, sizeof(line), "IP:%s", lanIpStr);
  oled.drawLine(7, line);

  oled.display();
}

// Optional INA219 I2C Battery Monitor (0x40); probed once at setup
float readBatteryVoltage() {
  if (!inaAvailable) return -1.0f;
  Wire.beginTransmission(0x40);
  Wire.write(0x02); // Bus Voltage Register
  Wire.endTransmission(false);
  Wire.requestFrom((uint8_t)0x40, (uint8_t)2);
  if (Wire.available() == 2) {
    uint16_t raw = (Wire.read() << 8) | Wire.read();
    return ((raw >> 3) * 0.004f);
  }
  return -1.0f;
}

// -------------------- RouterBridge RPC Methods --------------------
// Keep payload <= 150 bytes to stay safely inside Arduino_RouterBridge's 256B limit.
String rpc_get_telemetry() {
  lastBridgePingMs = millis();
  float vbat = readBatteryVoltage();
  if (inaAvailable && vbat > 4.0f && vbat < 9.9f) batteryLow = true;
  else if (vbat > 10.4f || !inaAvailable) batteryLow = false;

  int diagMask = (oledAvailable ? 1 : 0) | (ahtAvailable ? 2 : 0) | (mpuAvailable ? 4 : 0) |
                 (mlxAvailable ? 8 : 0) | (inaAvailable ? 16 : 0) | (usAlive ? 32 : 0);
  char buf[228];
  snprintf(
    buf, sizeof(buf),
    "v2,%d,%.2f,%.2f,%.1f,%.1f,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f,%.2f,%c,%.1f,%.0f,%.1f,%.0f,%d,%d,%.0f,%.0f,%.0f,%.0f,%.0f,%.0f,%.0f,%.2f,%d,%d,%d,%d,%u",
    (int)currentMode, poseX, poseY, poseYawDeg,
    sharpDustUgm3, mq2RawV, mq135RawV, mq2BaseV, mq135BaseV,
    flameMax, flameN, flameE, flameS, flameW, flameDirChar,
    ahtTempC, ahtHumidity, objTempC, ultrasonicCm, turretAngle, currentWaypoint + 1,
    sonarBins[0], sonarBins[1], sonarBins[2], sonarBins[3], sonarBins[4], sonarBins[5], sonarBins[6],
    vbat, activeLeftPwm, activeRightPwm, mpuAvailable ? 1 : 0, diagMask, (unsigned int)sensorFaultMask
  );
  return String(buf);
}

void rpc_set_trim(int trimPwm) {
  motorTrimPwm = constrain(trimPwm, -40, 40);
}

void rpc_set_ip(String ipText) {
  ipText.trim();
  if (ipText.length() == 0) return;
  ipText.toCharArray(lanIpStr, sizeof(lanIpStr));
}

void rpc_set_pose(float x, float y, float yaw) {
  poseX = constrain(x, 0.0f, arenaMaxX);
  poseY = constrain(y, 0.0f, arenaMaxY);
  poseYawDeg = yaw;
}

void rpc_set_speed_scale(int pct) {
  speedScalePct = constrain(pct, 60, 125);
}

void rpc_set_target_offset(float normX) {
  visionOffsetX = normX;
  lastVisionOffMs = millis();
}

void rpc_notify_clean(int calm) {
  cleanAirCalm = (calm != 0);
}

void rpc_set_waypoint_idx(int idx) {
  currentWaypoint = constrain(idx, 0, max(0, numWaypoints - 1));
  waypointStartMs = millis();
}

void rpc_set_arena(float w, float h) {
  arenaMaxX = constrain(w, 1.5f, 12.0f);
  arenaMaxY = constrain(h, 1.5f, 12.0f);
}

void rpc_set_waypoints(String wpCsv) {
  // Compact CSV: "x1,y1;x2,y2;..." (<= 75 bytes safely under RouterBridge 256B cap)
  int count = 0;
  int start = 0;
  while (start < (int)wpCsv.length() && count < 6) {
    int semi = wpCsv.indexOf(';', start);
    if (semi < 0) semi = wpCsv.length();
    String pair = wpCsv.substring(start, semi);
    int comma = pair.indexOf(',');
    if (comma > 0) {
      float wx = constrain(pair.substring(0, comma).toFloat(), 0.2f, arenaMaxX - 0.2f);
      float wy = constrain(pair.substring(comma + 1).toFloat(), 0.2f, arenaMaxY - 0.2f);
      PATROL_WAYPOINTS[count][0] = wx;
      PATROL_WAYPOINTS[count][1] = wy;
      count++;
    }
    start = semi + 1;
  }
  if (count >= 2) {
    numWaypoints = count;
    currentWaypoint = 0;
    waypointStartMs = millis();
  }
}

void rpc_set_pump(int active) {
  pumpRelayed = (active != 0);
  if (pcfAvailable) {
    // Active-LOW opto-isolated relay on PCF8574 P0 (0xFF=all off, 0xFE=P0 ON)
    Wire.beginTransmission(PCF8574_ADDR);
    Wire.write(pumpRelayed ? (uint8_t)0xFE : (uint8_t)0xFF);
    Wire.endTransmission();
  }
}

void rpc_set_suppress(int active) {
  if (active != 0) {
    currentMode = MODE_SUPPRESS;
    suppressStartedMs = millis();
    autoSweepEnabled = false;
    rpc_set_pump(1);
  } else {
    rpc_set_pump(0);
    suppressStartedMs = 0;
    if (currentMode == MODE_SUPPRESS) currentMode = MODE_ALERT;
  }
}

void rpc_set_mode(int modeVal) {
  currentMode = constrain(modeVal, 0, 7);
  if (currentMode == MODE_PATROL || currentMode == MODE_MANUAL) estopLatched = false;
  if (currentMode != MODE_PATROL && currentMode != MODE_RETURN_HOME) avoidPhase = 0;
}

void rpc_set_motor_invert(int invL, int invR) {
  invertLeft = (invL < 0) ? -1 : 1;
  invertRight = (invR < 0) ? -1 : 1;
}

void rpc_set_drive(int leftPwm, int rightPwm) {
  cmdLeftPwm = constrain(leftPwm, -255, 255);
  cmdRightPwm = constrain(rightPwm, -255, 255);
  lastManualCmdMs = millis();
}

void rpc_set_pan(int angleDeg, int autoSweep) {
  autoSweepEnabled = (autoSweep != 0);
  turretTargetAngle = constrain(angleDeg, 0, 180);
}

void rpc_set_alert(int active, int level) {
  alertActive = (active != 0);
  alertLevel = level;
}

void rpc_reset_pose() {
  poseX = 0.50f;
  poseY = 0.50f;
  poseYawDeg = 0.0f;
}

// -------------------- Setup & Main Loop --------------------
void setup() {
  bootMs = millis();
  analogReadResolution(12);

  pinMode(PIN_ENA, OUTPUT);
  pinMode(PIN_IN1, OUTPUT);
  pinMode(PIN_IN2, OUTPUT);
  pinMode(PIN_ENB, OUTPUT);
  pinMode(PIN_IN3, OUTPUT);
  pinMode(PIN_IN4, OUTPUT);
  writeMotorPins(0, 0);

  turretServo.attach(PIN_TURRET_SERVO);
  turretServo.write(90);

  pinMode(PIN_SHARP_ILED, OUTPUT);
  digitalWrite(PIN_SHARP_ILED, HIGH);
  pinMode(PIN_US_TRIG, OUTPUT);
  pinMode(PIN_US_ECHO, INPUT);
  pinMode(PIN_IR_WEST, INPUT_PULLUP);
  pinMode(PIN_BUZZER_LED, OUTPUT);
  digitalWrite(PIN_BUZZER_LED, HIGH);
  delay(55);
  digitalWrite(PIN_BUZZER_LED, LOW);

  Wire.begin();
  Wire.setClock(400000);

  oledAvailable = checkI2CDevice(OLED_ADDR) && oled.begin(OLED_ADDR, &Wire);
  if (oledAvailable) {
    oled.clear();
    oled.drawLine(0, "  AGNIRAKSHAK OS", true);
    oled.drawLine(2, "GITACVPS004 READY");
    oled.drawLine(4, "WARMING SENSORS...");
    oled.display();
  }

  initAHT30();
  initMPU6050();
  mlxAvailable = checkI2CDevice(MLX90614_ADDR);
  inaAvailable = checkI2CDevice(0x40);
  pcfAvailable = checkI2CDevice(PCF8574_ADDR);
  if (pcfAvailable) rpc_set_pump(0);

  // Initial loose-wire check on analog IR channels before entering WARMUP
  irConnected[0] = !isAnalogPinOpen(PIN_IR_NORTH);
  irConnected[1] = !isAnalogPinOpen(PIN_IR_EAST);
  irConnected[2] = !isAnalogPinOpen(PIN_IR_SOUTH);
  for (int ch = 0; ch < 3; ch++) {
    if (!irConnected[ch]) sensorFaultMask |= (1 << ch);
  }

  Bridge.begin();
  Bridge.provide("get_telemetry", rpc_get_telemetry);
  Bridge.provide("set_ip", rpc_set_ip);
  Bridge.provide("set_mode", rpc_set_mode);
  Bridge.provide("set_trim", rpc_set_trim);
  Bridge.provide("set_speed_scale", rpc_set_speed_scale);
  Bridge.provide("set_target_offset", rpc_set_target_offset);
  Bridge.provide("set_waypoints", rpc_set_waypoints);
  Bridge.provide("set_waypoint_idx", rpc_set_waypoint_idx);
  Bridge.provide("set_arena", rpc_set_arena);
  Bridge.provide("notify_clean", rpc_notify_clean);
  Bridge.provide("set_pump", rpc_set_pump);
  Bridge.provide("set_suppress", rpc_set_suppress);
  Bridge.provide("set_motor_invert", rpc_set_motor_invert);
  Bridge.provide("set_drive", rpc_set_drive);
  Bridge.provide("set_pan", rpc_set_pan);
  Bridge.provide("set_alert", rpc_set_alert);
  Bridge.provide("reset_pose", rpc_reset_pose);
  Bridge.provide("set_pose", rpc_set_pose);
}

void loop() {
  unsigned long now = millis();

  // Optional PCF8574 P1 Hardware E-Stop / Pause Switch (active LOW -> GND)
  if (pcfAvailable && (now - lastPcfPollMs >= 80UL)) {
    lastPcfPollMs = now;
    Wire.requestFrom(PCF8574_ADDR, (uint8_t)1);
    if (Wire.available() >= 1) {
      uint8_t pcfVal = Wire.read();
      bool btnDown = ((pcfVal & 0x02) == 0);
      if (btnDown && !prevEstopBtnDown) {
        estopLatched = !estopLatched;
        if (estopLatched) {
          currentMode = MODE_IDLE;
          rpc_set_pump(0);
          targetLeftPwm = 0;
          targetRightPwm = 0;
        } else {
          currentMode = MODE_PATROL;
          waypointStartMs = now;
        }
        chimeUntilMs = now + 140UL;
      }
      prevEstopBtnDown = btnDown;
    }
  }

  sampleSharpDust(now);
  sampleAnalogAndIR(now);
  updateTurretAndUltrasonic(now);
  updateAHT30NonBlocking(now);
  updateNavigation(now);
  updateMotorRamping(now);
  updateOdometry(now);
  updateOLED(now);

  if (alertActive) {
    bool pulse = ((now / 250) % 2) == 0;
    digitalWrite(PIN_BUZZER_LED, pulse ? HIGH : LOW);
  } else if (chimeUntilMs > now) {
    digitalWrite(PIN_BUZZER_LED, HIGH);
  } else {
    digitalWrite(PIN_BUZZER_LED, LOW);
  }
}

/*
 * Project AgniRakshak (GITACVPS004) — Arduino UNO R4 WiFi Emergency Desk Beacon
 *
 * Features:
 *  - Built-in 12x8 LED Matrix hazard / safe visual animations
 *  - External 128x64 I2C SSD1306 OLED (A4=SDA, A5=SCL, addr 0x3C)
 *  - Dual-tone non-blocking emergency siren on D8
 *  - Local Pushbutton on D2 (short press: silence siren, long press: test alarm)
 *  - Local LAN HTTP Server (:80) for instant zero-lag triggers from UNO Q & Android/Windows/Web apps
 *  - Optional Firebase RTDB HTTPS polling fallback when FIREBASE_HOST is configured
 */

#include <WiFiS3.h>
#include "Arduino_LED_Matrix.h"
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

// -------------------- Configuration --------------------
const char WIFI_SSID[] = "YOUR_WIFI_SSID";
const char WIFI_PASS[] = "YOUR_WIFI_PASSWORD";

// Optional Firebase RTDB host (without https://), leave empty "" for LAN-only mode
const char FIREBASE_HOST[] = ""; // e.g. "agnirakshak-live-default-rtdb.firebaseio.com"

// -------------------- Hardware Pins --------------------
const int PIN_BUZZER = 8;
const int PIN_BUTTON = 2; // Connect momentary switch between D2 and GND

Adafruit_SSD1306 display(128, 64, &Wire, -1);
ArduinoLEDMatrix matrix;
WiFiServer server(80);
WiFiSSLClient sslClient;

bool oledOk = false;
bool sirenActive = false;
bool alarmLatched = false;
String currentZone = "All Zones Clear";
String currentSummary = "Monitoring Rover...";

unsigned long lastSirenStepMs = 0;
unsigned long lastMatrixMs = 0;
unsigned long lastOledMs = 0;
unsigned long lastFirebasePollMs = 0;
unsigned long lastWifiCheckMs = 0;
unsigned long buttonDownMs = 0;
bool buttonWasDown = false;
bool sirenHighTone = false;
bool matrixToggle = false;

// 12x8 LED Matrix bitmaps
const uint32_t FRAME_SAFE_A[] = {
  0x00000000,
  0x00600900,
  0x00000000
};

const uint32_t FRAME_SAFE_B[] = {
  0x00000000,
  0x00000000,
  0x00000000
};

const uint32_t FRAME_FIRE_A[] = {
  0x183c7e7e,
  0x7e3c1800,
  0x00181800
};

const uint32_t FRAME_FIRE_B[] = {
  0x3c7effff,
  0xffff7e3c,
  0x18181818
};

// -------------------- Helper: Extract JSON String Value --------------------
String extractJsonField(const String& body, const String& key) {
  String needle = "\"" + key + "\":";
  int idx = body.indexOf(needle);
  if (idx < 0) return "";
  int start = idx + needle.length();
  while (start < (int)body.length() && (body[start] == ' ' || body[start] == '"')) {
    start++;
  }
  int end = start;
  while (end < (int)body.length() && body[end] != '"' && body[end] != ',' && body[end] != '}') {
    end++;
  }
  return body.substring(start, end);
}

// -------------------- Handle Local HTTP Clients --------------------
void handleHttpClients() {
  WiFiClient client = server.available();
  if (!client) return;

  String reqLine = "";
  String body = "";
  int contentLength = 0;
  unsigned long timeout = millis() + 600;

  while (client.connected() && millis() < timeout) {
    if (client.available()) {
      String line = client.readStringUntil('\n');
      line.trim();
      if (reqLine.length() == 0) {
        reqLine = line;
      } else if (line.startsWith("Content-Length:")) {
        contentLength = line.substring(15).toInt();
      } else if (line.length() == 0) {
        if (contentLength > 0) {
          int readCount = 0;
          while (readCount < contentLength && millis() < timeout) {
            if (client.available()) {
              body += (char)client.read();
              readCount++;
            }
          }
        }
        break;
      }
    }
  }

  if (reqLine.startsWith("OPTIONS ")) {
    client.println("HTTP/1.1 204 No Content");
    client.println("Access-Control-Allow-Origin: *");
    client.println("Access-Control-Allow-Methods: GET, POST, OPTIONS");
    client.println("Access-Control-Allow-Headers: Content-Type");
    client.println("Connection: close");
    client.println();
    client.stop();
    return;
  }

  if (reqLine.indexOf("POST /alert") >= 0) {
    sirenActive = true;
    alarmLatched = true;
    String z = extractJsonField(body, "zone");
    String s = extractJsonField(body, "summary");
    if (z.length() > 0) currentZone = z;
    if (s.length() > 0) currentSummary = s;
  } else if (reqLine.indexOf("POST /clear") >= 0) {
    sirenActive = false;
    alarmLatched = false;
    noTone(PIN_BUZZER);
    currentZone = "All Zones Clear";
    currentSummary = "Monitoring Rover...";
  } else if (reqLine.indexOf("POST /silence") >= 0) {
    sirenActive = false;
    noTone(PIN_BUZZER);
  }

  // Send CORS-friendly JSON response so Web/Flutter can talk to beacon directly
  client.println("HTTP/1.1 200 OK");
  client.println("Content-Type: application/json");
  client.println("Access-Control-Allow-Origin: *");
  client.println("Access-Control-Allow-Methods: GET, POST, OPTIONS");
  client.println("Access-Control-Allow-Headers: Content-Type");
  client.println("Connection: close");
  client.println();
  client.print("{\"ok\":true,\"siren_active\":");
  client.print(sirenActive ? "true" : "false");
  client.print(",\"alarm_latched\":");
  client.print(alarmLatched ? "true" : "false");
  client.print(",\"zone\":\"");
  client.print(currentZone);
  client.println("\"}");
  client.stop();
}

// -------------------- Optional Firebase RTDB Polling --------------------
void pollFirebase(unsigned long now) {
  if (strlen(FIREBASE_HOST) == 0 || (now - lastFirebasePollMs < 2500)) return;
  lastFirebasePollMs = now;

  if (!sslClient.connect(FIREBASE_HOST, 443)) {
    return;
  }
  sslClient.print("GET /agnirakshak/live/beacon.json HTTP/1.1\r\nHost: ");
  sslClient.print(FIREBASE_HOST);
  sslClient.print("\r\nConnection: close\r\n\r\n");

  unsigned long waitStart = millis();
  String payload = "";
  bool inBody = false;
  while (sslClient.connected() && (millis() - waitStart < 1200)) {
    while (sslClient.available()) {
      String line = sslClient.readStringUntil('\n');
      if (line == "\r") {
        inBody = true;
      } else if (inBody) {
        payload += line;
      }
    }
  }
  sslClient.stop();

  if (payload.indexOf("\"siren_active\":true") >= 0 && payload.indexOf("\"silenced\":true") < 0) {
    sirenActive = true;
    alarmLatched = true;
    currentZone = "Cloud Alert";
    currentSummary = "Firebase hazard trigger!";
  } else if (payload.indexOf("\"siren_active\":false") >= 0) {
    sirenActive = false;
    alarmLatched = false;
    noTone(PIN_BUZZER);
    currentZone = "All Zones Clear";
    currentSummary = "Monitoring Rover...";
  }
}

// -------------------- Button, Siren, Matrix & OLED --------------------
void updateButton(unsigned long now) {
  bool isDown = (digitalRead(PIN_BUTTON) == LOW);
  if (isDown && !buttonWasDown) {
    buttonWasDown = true;
    buttonDownMs = now;
  } else if (!isDown && buttonWasDown) {
    buttonWasDown = false;
    unsigned long held = now - buttonDownMs;
    if (held >= 1400) {
      // Long press: self-test siren
      sirenActive = !sirenActive;
      alarmLatched = sirenActive;
      if (!sirenActive) {
        noTone(PIN_BUZZER);
        currentZone = "All Zones Clear";
        currentSummary = "Self-test ended";
      } else {
        currentZone = "Self-Test Mode";
        currentSummary = "Manual Beacon Test";
      }
    } else if (held >= 40) {
      // Short press: silence active siren
      sirenActive = false;
      noTone(PIN_BUZZER);
    }
  }
}

void updateSiren(unsigned long now) {
  if (!sirenActive) {
    noTone(PIN_BUZZER);
    return;
  }
  if (now - lastSirenStepMs >= 260) {
    lastSirenStepMs = now;
    sirenHighTone = !sirenHighTone;
    tone(PIN_BUZZER, sirenHighTone ? 1320 : 880);
  }
}

void updateVisuals(unsigned long now) {
  if (now - lastMatrixMs >= (alarmLatched ? 220 : 900)) {
    lastMatrixMs = now;
    matrixToggle = !matrixToggle;
    if (alarmLatched) {
      matrix.loadFrame(matrixToggle ? FRAME_FIRE_A : FRAME_FIRE_B);
    } else {
      matrix.loadFrame(matrixToggle ? FRAME_SAFE_A : FRAME_SAFE_B);
    }
  }

  if (oledOk && (now - lastOledMs >= 450)) {
    lastOledMs = now;
    display.clearDisplay();
    display.setTextSize(1);
    display.setTextColor(SSD1306_WHITE);
    display.setCursor(0, 0);

    display.println(alarmLatched ? "!! FIRE BEACON ALERT !!" : "AGNIRAKSHAK BEACON");
    display.print("IP: ");
    display.println(WiFi.localIP());
    display.print("Siren: ");
    display.println(sirenActive ? "ACTIVE" : (alarmLatched ? "SILENCED" : "STANDBY"));
    display.println("--------------------");
    display.print("Zone: ");
    display.println(currentZone);
    display.println(currentSummary);
    display.display();
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_BUZZER, OUTPUT);
  pinMode(PIN_BUTTON, INPUT_PULLUP);
  noTone(PIN_BUZZER);

  matrix.begin();
  matrix.loadFrame(FRAME_SAFE_A);

  Wire.begin();
  oledOk = display.begin(SSD1306_SWITCHCAPVCC, 0x3C);
  if (oledOk) {
    display.clearDisplay();
    display.setTextSize(1);
    display.setTextColor(SSD1306_WHITE);
    display.setCursor(0, 16);
    display.println("Connecting WiFi...");
    display.display();
  }

  if (WiFi.status() != WL_NO_MODULE) {
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    unsigned long start = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - start < 15000) {
      delay(400);
    }
    server.begin();
  }
}

void maintainWifi(unsigned long now) {
  if (now - lastWifiCheckMs < 15000) return;
  lastWifiCheckMs = now;
  if (WiFi.status() != WL_CONNECTED && WiFi.status() != WL_NO_MODULE) {
    WiFi.begin(WIFI_SSID, WIFI_PASS);
  }
}

void loop() {
  unsigned long now = millis();
  maintainWifi(now);
  handleHttpClients();
  pollFirebase(now);
  updateButton(now);
  updateSiren(now);
  updateVisuals(now);
}

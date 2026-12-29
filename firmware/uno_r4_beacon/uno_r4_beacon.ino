/*
 * Project AgniRakshak (GITACVPS004) — Arduino UNO R4 WiFi Emergency Desk Beacon
 *
 * Production Features:
 *  - Built-in 12x8 LED Matrix hazard / safe visual animations
 *  - External 128x64 I2C SSD1306 OLED (A4=SDA, A5=SCL, addr 0x3C)
 *  - Dual-tone non-blocking emergency siren on D8 + Button (D2: short silence, long test)
 *  - EEPROM-persisted Wi-Fi & Firebase config (updated via SoftAP portal or USB Serial!)
 *  - Automatic SoftAP Failover ("AgniBeacon-Setup" / "agni1234" @ 192.168.4.1) if venue Wi-Fi fails
 *  - Local LAN HTTP Server (:80) + UDP :4210 AGNI_BEACON auto-discovery + Firebase HTTPS polling
 */

#include <EEPROM.h>
#include <WiFiS3.h>
#include <WiFiUdp.h>
#include "Arduino_LED_Matrix.h"
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

// -------------------- Default Credentials (Overridable via EEPROM / SoftAP / Serial) --------------------
const char DEFAULT_WIFI_SSID[] = "YOUR_WIFI_SSID";
const char DEFAULT_WIFI_PASS[] = "YOUR_WIFI_PASSWORD";
const char DEFAULT_FIREBASE_HOST[] = ""; // e.g. "agnirakshak-live-default-rtdb.firebaseio.com"
const unsigned int BEACON_DISCOVERY_PORT = 4210;
const uint32_t EEPROM_MAGIC = 0xA6120001UL;

struct BeaconNetConfig {
  uint32_t magic;
  char ssid[40];
  char pass[40];
  char fbHost[72];
};

BeaconNetConfig netCfg;

// -------------------- Hardware Pins --------------------
const int PIN_BUZZER = 8;
const int PIN_BUTTON = 2; // Momentary switch between D2 and GND

Adafruit_SSD1306 display(128, 64, &Wire, -1);
ArduinoLEDMatrix matrix;
WiFiServer server(80);
WiFiSSLClient sslClient;
WiFiUDP udpBroadcaster;
unsigned long lastUdpBroadcastMs = 0;

bool oledOk = false;
bool apModeActive = false;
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
const uint32_t FRAME_SAFE_A[] = { 0x00000000, 0x00600900, 0x00000000 };
const uint32_t FRAME_SAFE_B[] = { 0x00000000, 0x00000000, 0x00000000 };
const uint32_t FRAME_FIRE_A[] = { 0x183c7e7e, 0x7e3c1800, 0x00181800 };
const uint32_t FRAME_FIRE_B[] = { 0x3c7effff, 0xffff7e3c, 0x18181818 };

// -------------------- EEPROM & Config Helpers --------------------
void loadNetConfig() {
  EEPROM.get(0, netCfg);
  if (netCfg.magic != EEPROM_MAGIC) {
    netCfg.magic = EEPROM_MAGIC;
    strncpy(netCfg.ssid, DEFAULT_WIFI_SSID, sizeof(netCfg.ssid) - 1);
    netCfg.ssid[sizeof(netCfg.ssid) - 1] = '\0';
    strncpy(netCfg.pass, DEFAULT_WIFI_PASS, sizeof(netCfg.pass) - 1);
    netCfg.pass[sizeof(netCfg.pass) - 1] = '\0';
    strncpy(netCfg.fbHost, DEFAULT_FIREBASE_HOST, sizeof(netCfg.fbHost) - 1);
    netCfg.fbHost[sizeof(netCfg.fbHost) - 1] = '\0';
  }
}

void saveNetConfig() {
  netCfg.magic = EEPROM_MAGIC;
  EEPROM.put(0, netCfg);
}

String urlDecode(const String& src) {
  String out = "";
  for (int i = 0; i < (int)src.length(); i++) {
    char c = src[i];
    if (c == '+') out += ' ';
    else if (c == '%' && i + 2 < (int)src.length()) {
      char h1 = src[i + 1], h2 = src[i + 2];
      int v = (int)strtol((String(h1) + String(h2)).c_str(), nullptr, 16);
      out += (char)v;
      i += 2;
    } else {
      out += c;
    }
  }
  return out;
}

String extractQueryParam(const String& query, const String& key) {
  String pattern = key + "=";
  int idx = query.indexOf(pattern);
  if (idx < 0) return "";
  int start = idx + pattern.length();
  int end = query.indexOf('&', start);
  if (end < 0) end = query.indexOf(' ', start);
  if (end < 0) end = query.length();
  return urlDecode(query.substring(start, end));
}

String extractJsonField(const String& body, const String& key) {
  String needle = "\"" + key + "\":";
  int idx = body.indexOf(needle);
  if (idx < 0) return "";
  int start = idx + needle.length();
  while (start < (int)body.length() && (body[start] == ' ' || body[start] == '"')) start++;
  int end = start;
  while (end < (int)body.length() && body[end] != '"' && body[end] != ',' && body[end] != '}') end++;
  return body.substring(start, end);
}

void startSoftAP() {
  WiFi.disconnect();
  apModeActive = true;
  WiFi.beginAP("AgniBeacon-Setup", "agni1234");
  delay(800);
  server.begin();
}

void connectConfiguredWifi(bool allowApFallback) {
  if (strcmp(netCfg.ssid, "YOUR_WIFI_SSID") == 0 || strlen(netCfg.ssid) == 0) {
    if (allowApFallback) startSoftAP();
    return;
  }
  if (WiFi.status() == WL_NO_MODULE) return;
  apModeActive = false;
  WiFi.begin(netCfg.ssid, netCfg.pass);
  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < 10000) {
    delay(350);
  }
  if (WiFi.status() == WL_CONNECTED) {
    server.begin();
  } else if (allowApFallback) {
    startSoftAP();
  }
}

void handleSerialConfig() {
  if (!Serial.available()) return;
  String line = Serial.readStringUntil('\n');
  line.trim();
  if (line.startsWith("WIFI:")) {
    int comma = line.indexOf(',', 5);
    if (comma > 5) {
      String s = line.substring(5, comma);
      String p = line.substring(comma + 1);
      s.toCharArray(netCfg.ssid, sizeof(netCfg.ssid));
      p.toCharArray(netCfg.pass, sizeof(netCfg.pass));
      saveNetConfig();
      Serial.println("Saved WiFi to EEPROM; reconnecting...");
      connectConfiguredWifi(true);
    }
  } else if (line.startsWith("FB:")) {
    String h = line.substring(3);
    h.toCharArray(netCfg.fbHost, sizeof(netCfg.fbHost));
    saveNetConfig();
    Serial.println("Saved Firebase host to EEPROM.");
  }
}

// -------------------- Handle Local HTTP Clients & SoftAP Setup Portal --------------------
void handleHttpClients() {
  WiFiClient client = server.available();
  if (!client) return;

  String reqLine = "";
  String body = "";
  int contentLength = 0;
  unsigned long timeout = millis() + 700;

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

  if (reqLine.startsWith("GET / ") || reqLine.startsWith("GET /wifi")) {
    client.println("HTTP/1.1 200 OK");
    client.println("Content-Type: text/html");
    client.println("Connection: close");
    client.println();
    client.print("<!doctype html><html><body style='font-family:sans-serif;background:#0b101b;color:#f8fafc;padding:24px'>");
    client.print("<h2>AgniRakshak Beacon Setup</h2>");
    client.print("<form action='/save' method='GET'>");
    client.print("Wi-Fi SSID:<br><input name='ssid' value='" + String(netCfg.ssid) + "' style='padding:6px;width:240px'><br><br>");
    client.print("Wi-Fi Password:<br><input name='pass' type='password' value='" + String(netCfg.pass) + "' style='padding:6px;width:240px'><br><br>");
    client.print("Firebase Host (optional):<br><input name='fb' value='" + String(netCfg.fbHost) + "' style='padding:6px;width:240px'><br><br>");
    client.print("<button type='submit' style='padding:8px 16px;background:#38bdf8;border:0;font-weight:bold'>Save &amp; Connect</button>");
    client.print("</form></body></html>");
    client.stop();
    return;
  }

  if (reqLine.startsWith("GET /save?")) {
    String q = reqLine.substring(10);
    String s = extractQueryParam(q, "ssid");
    String p = extractQueryParam(q, "pass");
    String fb = extractQueryParam(q, "fb");
    if (s.length() > 0) s.toCharArray(netCfg.ssid, sizeof(netCfg.ssid));
    p.toCharArray(netCfg.pass, sizeof(netCfg.pass));
    fb.toCharArray(netCfg.fbHost, sizeof(netCfg.fbHost));
    saveNetConfig();
    client.println("HTTP/1.1 200 OK");
    client.println("Content-Type: text/html");
    client.println("Connection: close");
    client.println();
    client.print("<html><body><h3>Saved! Connecting Beacon to " + String(netCfg.ssid) + "...</h3></body></html>");
    client.stop();
    delay(200);
    connectConfiguredWifi(true);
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

  client.println("HTTP/1.1 200 OK");
  client.println("Content-Type: application/json");
  client.println("Access-Control-Allow-Origin: *");
  client.println("Access-Control-Allow-Methods: GET, POST, OPTIONS");
  client.println("Access-Control-Allow-Headers: Content-Type");
  client.println("Connection: close");
  client.println();
  client.print("{\"ok\":true,\"ap_mode\":");
  client.print(apModeActive ? "true" : "false");
  client.print(",\"siren_active\":");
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
  if (apModeActive || strlen(netCfg.fbHost) == 0 || (now - lastFirebasePollMs < 2500)) return;
  lastFirebasePollMs = now;

  if (!sslClient.connect(netCfg.fbHost, 443)) return;
  sslClient.print("GET /agnirakshak/live/beacon.json HTTP/1.1\r\nHost: ");
  sslClient.print(netCfg.fbHost);
  sslClient.print("\r\nConnection: close\r\n\r\n");

  unsigned long waitStart = millis();
  String payload = "";
  bool inBody = false;
  while (sslClient.connected() && (millis() - waitStart < 1200)) {
    while (sslClient.available()) {
      String line = sslClient.readStringUntil('\n');
      if (line == "\r") inBody = true;
      else if (inBody) payload += line;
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

    display.println(alarmLatched ? "!! FIRE BEACON ALERT !!" : (apModeActive ? "BEACON SETUP AP MODE" : "AGNIRAKSHAK BEACON"));
    if (apModeActive) {
      display.println("WiFi: AgniBeacon-Setup");
      display.println("Open: http://192.168.4.1");
    } else {
      display.print("IP: ");
      display.println(WiFi.localIP());
    }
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

  loadNetConfig();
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

  // Hold button D2 at power-on to force SoftAP portal immediately
  if (digitalRead(PIN_BUTTON) == LOW) {
    startSoftAP();
  } else {
    connectConfiguredWifi(true);
  }
}

void maintainWifi(unsigned long now) {
  if (apModeActive || (now - lastWifiCheckMs < 15000)) return;
  lastWifiCheckMs = now;
  if (WiFi.status() != WL_CONNECTED && WiFi.status() != WL_NO_MODULE) {
    WiFi.begin(netCfg.ssid, netCfg.pass);
  }
}

void broadcastDiscovery(unsigned long now) {
  if (apModeActive || (now - lastUdpBroadcastMs < 4000)) return;
  lastUdpBroadcastMs = now;
  if (WiFi.status() != WL_CONNECTED) return;
  IPAddress bcast(255, 255, 255, 255);
  if (udpBroadcaster.beginPacket(bcast, BEACON_DISCOVERY_PORT)) {
    udpBroadcaster.print("AGNI_BEACON:80");
    udpBroadcaster.endPacket();
  }
}

void loop() {
  unsigned long now = millis();
  handleSerialConfig();
  maintainWifi(now);
  broadcastDiscovery(now);
  handleHttpClients();
  pollFirebase(now);
  updateButton(now);
  updateSiren(now);
  updateVisuals(now);
}

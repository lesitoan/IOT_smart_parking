/*
 * smart_parking.ino
 * =================
 * ESP32 Smart Parking System
 *
 * Chức năng:
 *  - Đọc 4 cảm biến IR (ô đỗ xe)
 *  - Đọc 1 cảm biến IR cổng
 *  - Đọc cảm biến khói/lửa
 *  - Điều khiển servo (barie)
 *  - Hiển thị LCD I2C
 *  - Kết nối WiFi + MQTT
 *    + Subscribe: smart_parking/gate/cmd  → nhận lệnh open/close từ server
 *    + Publish:   smart_parking/gate/status → gửi trạng thái cổng
 *    + Publish:   smart_parking/slots       → gửi trạng thái 4 ô đỗ (JSON)
 *
 * Thư viện cần cài (Arduino Library Manager):
 *  - LiquidCrystal_I2C  (by Frank de Brabander)
 *  - ESP32Servo          (by Kevin Harrington)
 *  - PubSubClient        (by Nick O'Leary)
 *
 * ⚙️ Cấu hình: chỉnh sửa phần CONFIG bên dưới
 */

#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <ESP32Servo.h>
#include <WiFi.h>
#include <PubSubClient.h>

// ═══════════════════════════════════════════════════
//  CONFIG — chỉnh sửa theo môi trường của bạn
// ═══════════════════════════════════════════════════
const char* WIFI_SSID     = "Kim Ngan";
const char* WIFI_PASSWORD = "12341234";

const char* MQTT_BROKER   = "broker.hivemq.com";
const int   MQTT_PORT     = 1883;
const char* MQTT_CLIENT_ID = "smart_parking_esp32";

// Topics
const char* TOPIC_GATE_CMD    = "smart_parking/gate/cmd";     // subscribe (nhận lệnh)
const char* TOPIC_GATE_STATUS = "smart_parking/gate/status";  // publish   (gửi trạng thái)
const char* TOPIC_SLOTS       = "smart_parking/slots";        // publish   (gửi ô đỗ)
const char* TOPIC_FIRE_STATUS = "smart_parking/fire/status";  // publish   (gửi trạng thái cháy)

// ═══════════════════════════════════════════════════
//  PIN MAP
// ═══════════════════════════════════════════════════
#define IR1         32   // Ô đỗ 1
#define IR2         33   // Ô đỗ 2
#define IR3         25   // Ô đỗ 3
#define IR4         26   // Ô đỗ 4
#define IR_GATE     27   // Cảm biến cổng
#define FIRE_SENSOR 14   // Cảm biến lửa/khói
#define BUTTON      12   // Nút bấm thủ công
#define SERVO_PIN   13   // Servo barie
#define BUZZER_PIN  23   // Buzzer +

// ═══════════════════════════════════════════════════
//  CONSTANTS
// ═══════════════════════════════════════════════════
#define GATE_OPEN_ANGLE   0
#define GATE_CLOSE_ANGLE 90
#define DEBOUNCE_MS      300
#define PUBLISH_INTERVAL 2000   // ms giữa 2 lần publish slots
#define FIRE_BEEP_ON_MS  250
#define FIRE_BEEP_OFF_MS 250

// ═══════════════════════════════════════════════════
//  OBJECTS
// ═══════════════════════════════════════════════════
LiquidCrystal_I2C lcd(0x27, 16, 2);
Servo             gateServo;
WiFiClient        wifiClient;
PubSubClient      mqttClient(wifiClient);

// ═══════════════════════════════════════════════════
//  STATE
// ═══════════════════════════════════════════════════
bool          gateOpen       = false;
bool          fireAlarmActive = false;
bool          fireBuzzerOn   = false;
unsigned long lastBtnPress   = 0;
unsigned long lastPublish    = 0;
unsigned long lastFireBeepToggle = 0;

// ═══════════════════════════════════════════════════
//  FORWARD DECLARATIONS
// ═══════════════════════════════════════════════════
void openGate();
void closeGate();
void toggleGate();
void mqttCallback(char* topic, byte* payload, unsigned int length);
void mqttReconnect();
void publishGateStatus();
void publishSlots(int s1, int s2, int s3, int s4);
void publishFireStatus(bool fireAlert);
void updateLCD(int freeSlots, bool fireAlert);
void beepSuccess();
void handleFireEmergency(bool fireAlert);
void startFireAlarm();
void stopFireAlarm();
void updateFireAlarmBuzzer();

// ═══════════════════════════════════════════════════
//  SETUP
// ═══════════════════════════════════════════════════
void setup() {
  Serial.begin(115200);

  // Sensors & Button
  pinMode(IR1,         INPUT);
  pinMode(IR2,         INPUT);
  pinMode(IR3,         INPUT);
  pinMode(IR4,         INPUT);
  pinMode(IR_GATE,     INPUT);
  pinMode(FIRE_SENSOR, INPUT);
  pinMode(BUTTON,      INPUT);
  pinMode(BUZZER_PIN,  OUTPUT);
  digitalWrite(BUZZER_PIN, LOW);

  // Servo
  gateServo.attach(SERVO_PIN);
  gateServo.write(GATE_CLOSE_ANGLE);

  // LCD
  lcd.init();
  lcd.backlight();
  lcd.setCursor(0, 0);
  lcd.print("Connecting WiFi");

  // WiFi
  Serial.printf("[WiFi] Connecting to %s\n", WIFI_SSID);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.printf("\n[WiFi] Connected! IP: %s\n", WiFi.localIP().toString().c_str());

  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print("WiFi OK");
  lcd.setCursor(0, 1);
  lcd.print(WiFi.localIP());
  delay(1500);

  // MQTT
  mqttClient.setServer(MQTT_BROKER, MQTT_PORT);
  mqttClient.setCallback(mqttCallback);
  mqttReconnect();

  Serial.println("[System] Ready!");
}

// ═══════════════════════════════════════════════════
//  LOOP
// ═══════════════════════════════════════════════════
void loop() {
  // MQTT keep-alive
  if (!mqttClient.connected()) {
    mqttReconnect();
  }
  mqttClient.loop();

  // ── Đọc sensors ──
  int slot1 = digitalRead(IR1);
  int slot2 = digitalRead(IR2);
  int slot3 = digitalRead(IR3);
  int slot4 = digitalRead(IR4);
  int fire  = digitalRead(FIRE_SENSOR);
  int btn   = digitalRead(BUTTON);

  // IR: LOW = có xe (vật cản), HIGH = trống
  int freeSlots = (slot1 == HIGH) + (slot2 == HIGH)
                + (slot3 == HIGH) + (slot4 == HIGH);

  bool fireAlert = (fire == LOW);  // LOW = phát hiện lửa (tùy module)
  handleFireEmergency(fireAlert);

  // ── LCD ──
  updateLCD(freeSlots, fireAlert);

  // ── Serial log ──
  Serial.printf("[Sensor] Slots:%d%d%d%d Gate:%d Fire:%d Btn:%d Free:%d\n",
                slot1, slot2, slot3, slot4,
                digitalRead(IR_GATE), fire, btn, freeSlots);

  // ── Nút bấm thủ công ──
  if (!fireAlert && btn == HIGH && millis() - lastBtnPress > DEBOUNCE_MS) {
    lastBtnPress = millis();
    Serial.println("[Button] Pressed -> toggle gate");
    toggleGate();
  }

  // ── Publish định kỳ ──
  if (millis() - lastPublish >= PUBLISH_INTERVAL) {
    lastPublish = millis();
    publishSlots(slot1, slot2, slot3, slot4);
    publishGateStatus();
    publishFireStatus(fireAlert);
  }

  delay(100);
}

// ═══════════════════════════════════════════════════
//  GATE CONTROL
// ═══════════════════════════════════════════════════
void openGate() {
  gateServo.write(GATE_OPEN_ANGLE);
  gateOpen = true;
  Serial.println("[Gate] Opened");
  publishGateStatus();
}

void closeGate() {
  gateServo.write(GATE_CLOSE_ANGLE);
  gateOpen = false;
  Serial.println("[Gate] Closed");
  publishGateStatus();
}

void toggleGate() {
  if (gateOpen) closeGate();
  else          openGate();
}

// ═══════════════════════════════════════════════════
//  MQTT
// ═══════════════════════════════════════════════════
void mqttCallback(char* topic, byte* payload, unsigned int length) {
  // Đọc payload thành string
  String msg = "";
  for (unsigned int i = 0; i < length; i++) {
    msg += (char)payload[i];
  }
  msg.trim();

  Serial.printf("[MQTT] Message on '%s': %s\n", topic, msg.c_str());

  if (String(topic) == TOPIC_GATE_CMD) {
    if (msg == "open") {
      if (!fireAlarmActive) beepSuccess();
      openGate();
    } else if (msg == "close") {
      if (fireAlarmActive) {
        Serial.println("[MQTT] Close ignored during fire alert");
      } else {
        closeGate();
      }
    } else {
      Serial.printf("[MQTT] Unknown gate command: %s\n", msg.c_str());
    }
  }
}

void mqttReconnect() {
  int attempts = 0;
  while (!mqttClient.connected() && attempts < 5) {
    Serial.printf("[MQTT] Connecting to %s...\n", MQTT_BROKER);
    if (mqttClient.connect(MQTT_CLIENT_ID)) {
      Serial.println("[MQTT] Connected!");
      // Subscribe nhận lệnh cổng từ server
      mqttClient.subscribe(TOPIC_GATE_CMD);
      Serial.printf("[MQTT] Subscribed to %s\n", TOPIC_GATE_CMD);
    } else {
      Serial.printf("[MQTT] Failed (rc=%d), retry in 3s\n", mqttClient.state());
      delay(3000);
      attempts++;
    }
  }
}

void publishGateStatus() {
  const char* status = gateOpen ? "open" : "closed";
  mqttClient.publish(TOPIC_GATE_STATUS, status, true);  // retained
  Serial.printf("[MQTT] Published gate status: %s\n", status);
}

void publishSlots(int s1, int s2, int s3, int s4) {
  // IR LOW = có xe → occupied; HIGH = trống → empty
  // Build JSON string
  char buf[128];
  snprintf(buf, sizeof(buf),
    "{\"slot1\":\"%s\",\"slot2\":\"%s\",\"slot3\":\"%s\",\"slot4\":\"%s\"}",
    s1 == LOW ? "occupied" : "empty",
    s2 == LOW ? "occupied" : "empty",
    s3 == LOW ? "occupied" : "empty",
    s4 == LOW ? "occupied" : "empty"
  );
  mqttClient.publish(TOPIC_SLOTS, buf, true);  // retained
  Serial.printf("[MQTT] Published slots: %s\n", buf);
}

void publishFireStatus(bool fireAlert) {
  const char* status = fireAlert ? "alert" : "normal";
  mqttClient.publish(TOPIC_FIRE_STATUS, status, true);
  Serial.printf("[MQTT] Published fire status: %s\n", status);
}

// ═══════════════════════════════════════════════════
//  LCD
// ═══════════════════════════════════════════════════
void updateLCD(int freeSlots, bool fireAlert) {
  // Dòng 1: trống / cổng
  lcd.setCursor(0, 0);
  lcd.print("Free:");
  lcd.print(freeSlots);
  lcd.print(" Gate:");
  lcd.print(gateOpen ? "O" : "C");
  lcd.print("   ");

  // Dòng 2: cảnh báo lửa hoặc bình thường
  lcd.setCursor(0, 1);
  if (fireAlert) {
    lcd.print("!! FIRE ALERT!! ");
  } else {
    lcd.print("System Normal   ");
  }
}

void beepSuccess() {
  digitalWrite(BUZZER_PIN, HIGH);
  delay(80);
  digitalWrite(BUZZER_PIN, LOW);
}

void handleFireEmergency(bool fireAlert) {
  if (fireAlert) {
    startFireAlarm();
  } else {
    stopFireAlarm();
  }
}

void startFireAlarm() {
  if (!fireAlarmActive) {
    fireAlarmActive = true;
    fireBuzzerOn = false;
    lastFireBeepToggle = 0;
    Serial.println("[Fire] Alert -> open gate and start alarm");
    publishFireStatus(true);
  }

  updateFireAlarmBuzzer();

  if (!gateOpen) {
    openGate();
  }
}

void stopFireAlarm() {
  if (!fireAlarmActive) return;

  fireAlarmActive = false;
  fireBuzzerOn = false;
  digitalWrite(BUZZER_PIN, LOW);
  publishFireStatus(false);
  Serial.println("[Fire] Clear -> stop alarm");
}

void updateFireAlarmBuzzer() {
  unsigned long now = millis();
  unsigned long interval = fireBuzzerOn ? FIRE_BEEP_ON_MS : FIRE_BEEP_OFF_MS;

  if (lastFireBeepToggle == 0 || now - lastFireBeepToggle >= interval) {
    fireBuzzerOn = !fireBuzzerOn;
    lastFireBeepToggle = now;
    digitalWrite(BUZZER_PIN, fireBuzzerOn ? HIGH : LOW);
  }
}

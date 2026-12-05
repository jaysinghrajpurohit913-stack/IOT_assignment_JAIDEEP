// Bridge flood early-warning node (ESP32, Wokwi demo)
// Time is compressed: 2 s of simulation = one 15-minute reading.
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <ESP32Servo.h>
#include "alert_logic.h"

const int TRIG = 5, ECHO = 18, UP_POT = 34, BATT_POT = 35;
const int LED_L1 = 25, LED_L2 = 26, LED_L3 = 27, BUZZER = 14;
const int SERVO_A = 13, SERVO_B = 19;
const int BTN_SPIKE = 32, BTN_GAP = 33, SW_STUCK = 4, SW_NET = 15;
const unsigned long SAMPLE_MS = 2000;

LiquidCrystal_I2C lcd(0x27, 16, 2);
Servo barrierA, barrierB;
// Demo thresholds in metres. Replace with the values from results/summary.txt.
FloodLogic logic = {3.5f, 4.0f, 5.0f, 0.0f, 1.0f, 0.1f};

float frozen = NAN;
bool spikeReq = false, lastFault = false, lowBatt = false;
int lastLevel = 0;
unsigned long lastSample = 0, sampleNo = 0;

// Demo scale: sensor 400 cm = river 0 m; every 50 cm closer = +1 m
float readLevel() {
  digitalWrite(TRIG, LOW);  delayMicroseconds(2);
  digitalWrite(TRIG, HIGH); delayMicroseconds(10);
  digitalWrite(TRIG, LOW);
  unsigned long us = pulseIn(ECHO, HIGH, 40000);
  if (us == 0) return NAN;
  return (400.0f - us / 58.0f) / 50.0f;
}

float median5() {
  float v[5]; int n = 0;
  for (int i = 0; i < 5; i++) {
    float x = readLevel();
    if (!isnan(x)) {
      int j = n++;
      while (j > 0 && v[j - 1] > x) { v[j] = v[j - 1]; j--; }
      v[j] = x;
    }
    delay(30);
  }
  return n >= 3 ? v[n / 2] : NAN;
}

// In the field this sends SMS through the A7670C modem.
void notify(const String &msg) {
  if (digitalRead(SW_NET) == LOW) Serial.println("[NETWORK DOWN - queued] " + msg);
  else Serial.println("[SMS] " + msg);
}

void applyOutputs(int level) {          // always local: works with no network
  digitalWrite(LED_L1, level >= 1);
  digitalWrite(LED_L2, level == 2);
  digitalWrite(LED_L3, level == 3);
  barrierA.write(level == 3 ? 0 : 90);  // 0 = closed
  barrierB.write(level == 3 ? 0 : 90);
  if (level == 3) tone(BUZZER, 1500); else noTone(BUZZER);
}

void setup() {
  Serial.begin(115200);
  pinMode(TRIG, OUTPUT); pinMode(ECHO, INPUT);
  pinMode(LED_L1, OUTPUT); pinMode(LED_L2, OUTPUT); pinMode(LED_L3, OUTPUT);
  pinMode(BUZZER, OUTPUT);
  pinMode(BTN_SPIKE, INPUT_PULLUP); pinMode(BTN_GAP, INPUT_PULLUP);
  pinMode(SW_STUCK, INPUT_PULLUP);  pinMode(SW_NET, INPUT_PULLUP);
  barrierA.attach(SERVO_A); barrierB.attach(SERVO_B);
  lcd.init(); lcd.backlight();
  applyOutputs(0);
  Serial.println("Flood node ready. 2 s = 15 min.");
}

void loop() {
  if (digitalRead(BTN_SPIKE) == LOW) spikeReq = true;
  if (millis() - lastSample < SAMPLE_MS) { delay(10); return; }
  lastSample = millis();
  sampleNo++;

  float raw = median5();
  if (!isnan(raw)) raw += (sampleNo % 2) ? 0.005f : -0.005f;   // water ripple
  if (digitalRead(SW_STUCK) == LOW) { if (isnan(frozen)) frozen = raw; raw = frozen; }
  else frozen = NAN;
  if (spikeReq) { raw += 2.0f; spikeReq = false; Serial.println("(debris spike injected)"); }
  if (digitalRead(BTN_GAP) == LOW) raw = NAN;                   // hold = sensor silent

  float up = analogRead(UP_POT) * 8.0f / 4095.0f;               // upstream gauge, 0-8 m
  float volts = 11.0f + analogRead(BATT_POT) * 3.0f / 4095.0f;  // battery, 11-14 V

  int level = logic.step(raw, up);
  applyOutputs(level);

  Serial.printf("#%lu raw=%.2f used=%.2f up=%.2f batt=%.1fV level=%d%s%s%s\n",
                sampleNo, raw, logic.good, up, volts, level,
                logic.spike ? " SPIKE-IGNORED" : "", logic.stuck ? " STUCK" : "",
                logic.silent ? " SILENT" : "");

  if (level != lastLevel) {
    const char *who[] = {"ALL CLEAR: engineer + patrol", "L1 WATCH: engineer",
                         "L2 WARNING: patrol + engineer", "L3 CLOSE: patrol + engineer"};
    notify(who[level]);
    lastLevel = level;
  }
  bool fault = logic.stuck || logic.silent;
  if (fault && !lastFault) notify("SENSOR FAULT: using upstream gauge, engineer visit needed");
  lastFault = fault;
  if (volts < 12.0f && !lowBatt) { notify("LOW BATTERY"); lowBatt = true; }
  if (volts > 12.4f) lowBatt = false;

  const char *name[] = {"NORMAL", "WATCH", "CAUTION", "CLOSED"};
  lcd.clear();
  lcd.setCursor(0, 0); lcd.print("L"); lcd.print(level); lcd.print(" "); lcd.print(name[level]);
  if (fault) lcd.print(" FLT");
  lcd.setCursor(0, 1); lcd.print("B:"); lcd.print(logic.good, 2); lcd.print(" U:"); lcd.print(up, 2);
}

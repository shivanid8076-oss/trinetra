/*
 * ╔══════════════════════════════════════════════════════════════════╗
 * ║   TRINETRA AEGIS III — ESP32-S3 ENHANCED Firmware               ║
 * ║   Full Hardware Support + Advanced Algorithms                    ║
 * ║   GPS · IMU · Thermal · PID · Kalman · Watchdog                 ║
 * ╚══════════════════════════════════════════════════════════════════╝
 *
 * ADDITIONAL HARDWARE SUPPORT:
 * ────────────────────────────────────────────────────────────────────
 *  GPIO 9  → GPS NEO-6M TX (UART1 RX)
 *  GPIO 10 → GPS NEO-6M RX (UART1 TX)
 *  GPIO 11 → Battery Voltage Monitor (ADC via voltage divider)
 *  GPIO 12 → Ultrasonic Echo (HC-SR04)
 *  GPIO 13 → Ultrasonic Trig (HC-SR04)
 *  GPIO 14 → Current Sensor (ACS712 analog)
 *  GPIO 35 → MPU6050 INT (interrupt pin)
 *  I2C (21,47) → VL53L0X + MPU6050 + AMG8833 (I2C multiplexer recommended)
 *
 * LIBRARIES (install via Library Manager):
 *  - TinyGPSPlus           ≥ 1.0.3  (Mikal Hart)
 *  - MPU6050               ≥ 1.0.0  (ElectronicCats/TKJ Electronics)
 *  - Adafruit_AMG88xx      ≥ 1.4.1  (Adafruit)
 *  - ESP32Ping             ≥ 1.7    (Martin Sloup)
 *  - AsyncTCP              ≥ 1.1.1  (me-no-dev)
 *  - ESP32Time             ≥ 2.0.0  (Felix Biego)
 */

#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <DHT.h>
#include <Wire.h>
#include <Adafruit_VL53L0X.h>
#include <ESP32Servo.h>
#include <Adafruit_NeoPixel.h>
#include <TinyGPSPlus.h>
#include <Adafruit_AMG88xx.h>
#include <esp_task_wdt.h>
#include <esp_arduino_version.h>
#include <driver/rtc_io.h>
#include <cmath>

// ═══════════════════════════════════════════════════════════════
//  CONFIGURATION
// ═══════════════════════════════════════════════════════════════
const char* WIFI_SSID       = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD   = "YOUR_WIFI_PASSWORD";
const char* API_SERVER      = "http://192.168.1.100:5000";
const char* NODE_ID         = "AEGIS-01";
const char* CITY            = "Delhi";
const int   REPORT_INTERVAL_MS  = 2000;
const float FIRE_CONF_THRESHOLD = 0.65f;
const int   OBSTACLE_THRESHOLD  = 250;
const int   SMOKE_BASELINE      = 400;
const int   WDT_TIMEOUT         = 10;

// Sensor Calibration Constants
const float BATTERY_MAX_VOLT    = 12.6f;  // 3S LiPo fully charged
const float BATTERY_MIN_VOLT    = 9.0f;   // 3S LiPo cutoff
const float TEMP_BASELINE       = 25.0f;
const float TEMP_SCALE          = 75.0f;
const float THERMAL_BASELINE    = 30.0f;
const float THERMAL_SCALE       = 70.0f;
const float ACS712_OFFSET       = 2.5f;   // Zero-current voltage
const float ACS712_SENSITIVITY  = 0.1f;   // V/A for 20A version
const int   LIDAR_MAX_RANGE     = 8000;   // mm
const int   ULTRASONIC_MAX      = 400;    // cm
const float GYRO_SCALE          = 131.0f; // LSB/°/s
const int   GPS_TIMEOUT_MS      = 60000;  // 60 seconds
const int   DHT_READ_INTERVAL   = 2000;   // 2 seconds minimum
const int   NOZZLE_CENTER       = 90;
const int   NOZZLE_MIN          = 0;
const int   NOZZLE_MAX          = 180;
const float ACCEL_MIN_MAGNITUDE = 100.0f;  // LSB
const float HEADING_DT_MIN      = 0.001f;
const float HEADING_DT_MAX      = 0.1f;

// ═══════════════════════════════════════════════════════════════
//  GPIO PIN DEFINITIONS (same as before + new sensors)
// ═══════════════════════════════════════════════════════════════
#define PIN_DHT        4
#define PIN_MQ2_AO     7
#define PIN_MQ2_DO     6
#define PIN_FLAME      5
#define PIN_PUMP       15
#define PIN_SERVO      16
#define PIN_BUZZER     17
#define PIN_NEOPIXEL   48
#define PIN_STBY       38
#define PIN_AIN1       39
#define PIN_AIN2       40
#define PIN_BIN1       41
#define PIN_BIN2       42
#define PIN_PWMA       45
#define PIN_PWMB       46
#define PIN_SDA        21
#define PIN_SCL        47
#define PIN_CAM_RX     18
#define PIN_CAM_TX     8

// New pins for advanced hardware
#define PIN_GPS_RX     9
#define PIN_GPS_TX     10
#define PIN_BATTERY    11
#define PIN_ULTRASONIC_ECHO  12
#define PIN_ULTRASONIC_TRIG  13
#define PIN_CURRENT    14
#define PIN_MPU_INT    35

// ═══════════════════════════════════════════════════════════════
//  HARDWARE OBJECTS
// ═══════════════════════════════════════════════════════════════
DHT                    dht(PIN_DHT, DHT22);  // Upgraded to DHT22
Adafruit_VL53L0X       lidar;
Servo                  nozzleServo;
Adafruit_NeoPixel      neo(1, PIN_NEOPIXEL, NEO_GRB + NEO_KHZ800);
HardwareSerial         camSerial(2);
HardwareSerial         gpsSerial(1);
TinyGPSPlus            gps;
Adafruit_AMG88xx       thermalCam;
bool                   lidarAvailable = false;
bool                   thermalAvailable = false;
bool                   mpuAvailable = false;

void initWatchdog() {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  esp_task_wdt_config_t wdt_config = {
    .timeout_ms = (uint32_t)WDT_TIMEOUT * 1000,
    .idle_core_mask = (1 << portNUM_PROCESSORS) - 1,
    .trigger_panic = true
  };
  esp_task_wdt_init(&wdt_config);
#else
  esp_task_wdt_init(WDT_TIMEOUT, true);
#endif
  esp_task_wdt_add(NULL);
}

// MPU6050 manual I2C implementation (or use library)
const int MPU_ADDR = 0x68;

// ═══════════════════════════════════════════════════════════════
//  STATE MACHINE
// ═══════════════════════════════════════════════════════════════
enum RobotState {
  STATE_BOOT, STATE_CALIBRATE, STATE_PATROL, STATE_INVESTIGATE,
  STATE_SUPPRESS, STATE_AVOID, STATE_HALT, STATE_SOS, STATE_RETURN_TO_BASE,
  STATE_THERMAL_SCAN, STATE_GPS_ACQUIRE
};

RobotState  currentState = STATE_BOOT;
String      stateNames[] = {"BOOT","CALIBRATE","PATROL","INVESTIGATE",
                             "SUPPRESS","AVOID","HALT","SOS","RETURN_TO_BASE",
                             "THERMAL_SCAN","GPS_ACQUIRE"};

// ═══════════════════════════════════════════════════════════════
//  SENSOR DATA STRUCT (Enhanced)
// ═══════════════════════════════════════════════════════════════
struct SensorData {
  // Environmental
  float   temperature     = 0;
  float   humidity        = 0;
  int     smoke_level     = 0;
  bool    mq2_alert       = false;
  bool    flame           = false;
  
  // Vision & Thermal
  bool    cam_fire        = false;
  float   cam_confidence  = 0;
  float   thermal_max     = 0;
  float   thermal_avg     = 0;
  float   thermal_center  = 0;
  
  // Fire Detection
  float   fire_confidence = 0;
  bool    fire_alert      = false;
  
  // Actuators
  bool    pump_active     = false;
  int     nozzle_angle    = 90;
  
  // Navigation
  int     lidar_dist_mm   = 8000;
  int     ultrasonic_cm   = 400;
  float   heading_deg     = 0;
  float   pitch_deg       = 0;
  float   roll_deg        = 0;
  
  // GPS
  float   latitude        = 0;
  float   longitude       = 0;
  float   altitude        = 0;
  int     satellites      = 0;
  float   speed_kmh       = 0;
  bool    gps_valid       = false;
  
  // System Health
  int     rssi            = -100;
  long    uptime_s        = 0;
  float   battery_volt    = 0;
  float   battery_pct     = 0;
  float   pump_current    = 0;
  float   speed_cms       = 0;
  int     heap_free       = 0;
  
  // Navigation State
  float   target_lat      = 0;
  float   target_lon      = 0;
  float   distance_to_target = 0;
  float   bearing_to_target  = 0;
} sensors;

// ═══════════════════════════════════════════════════════════════
//  KALMAN FILTER (Enhanced Multi-variable)
// ═══════════════════════════════════════════════════════════════
struct KalmanFilter {
  float estimate = 0.0;
  float error = 0.1;
  float q = 0.001;  // Process noise
  float r = 0.1;    // Measurement noise
  
  float update(float measurement) {
    float kg = error / (error + r);
    estimate = estimate + kg * (measurement - estimate);
    error = (1.0 - kg) * error + fabs(estimate) * q;
    return estimate;
  }
  
  void reset() {
    estimate = 0.0;
    error = 0.1;
  }
};

KalmanFilter kalman_fire;
KalmanFilter kalman_heading;
KalmanFilter kalman_temperature;

// ═══════════════════════════════════════════════════════════════
//  PID CONTROLLER (for motor control)
// ═══════════════════════════════════════════════════════════════
class PIDController {
private:
  float kp, ki, kd;
  float prev_error = 0;
  float integral = 0;
  float output_min, output_max;
  unsigned long last_time = 0;
  
public:
  PIDController(float p, float i, float d, float min_out, float max_out) 
    : kp(p), ki(i), kd(d), output_min(min_out), output_max(max_out) {}
  
  float compute(float setpoint, float measured) {
    unsigned long now = millis();
    float dt = (now - last_time) / 1000.0;
    if (dt <= 0) dt = 0.02;  // 50Hz default
    last_time = now;
    
    float error = setpoint - measured;
    integral += error * dt;
    
    // Anti-windup
    integral = constrain(integral, -100, 100);
    
    float derivative = (error - prev_error) / dt;
    prev_error = error;
    
    float output = kp * error + ki * integral + kd * derivative;
    return constrain(output, output_min, output_max);
  }
  
  void reset() {
    prev_error = 0;
    integral = 0;
  }
};

PIDController heading_pid(2.0, 0.1, 0.5, -255, 255);
PIDController speed_pid(1.5, 0.05, 0.3, 0, 255);

// ═══════════════════════════════════════════════════════════════
//  MOTOR CONTROL (Enhanced with PID)
// ═══════════════════════════════════════════════════════════════
int currentSpeed = 0;
float targetHeading = 0.0f;

void motorsEnable() { 
  digitalWrite(PIN_STBY, HIGH);
  delayMicroseconds(10);
}

void motorsDisable() { 
  // Clear PWM outputs first (safe state before STBY)
  analogWrite(PIN_PWMA, 0);
  analogWrite(PIN_PWMB, 0);
  delayMicroseconds(10);
  digitalWrite(PIN_STBY, LOW);
}

void setMotorsPWM(int left, int right) {
  left  = constrain(left, -255, 255);
  right = constrain(right, -255, 255);
  
  digitalWrite(PIN_AIN1, left > 0 ? HIGH : LOW);
  digitalWrite(PIN_AIN2, left > 0 ? LOW : HIGH);
  analogWrite(PIN_PWMA, abs(left));
  
  digitalWrite(PIN_BIN1, right > 0 ? HIGH : LOW);
  digitalWrite(PIN_BIN2, right > 0 ? LOW : HIGH);
  analogWrite(PIN_PWMB, abs(right));
}

void driveWithHeading(int base_speed, float heading_correction) {
  heading_correction = constrain(heading_correction, -100.0f, 100.0f);
  motorsEnable();
  int left  = constrain(base_speed - (int)heading_correction, -255, 255);
  int right = constrain(base_speed + (int)heading_correction, -255, 255);
  setMotorsPWM(left, right);
  sensors.speed_cms = (base_speed / 255.0f) * 40.0f;
}

void driveForward(int speed=200)  { 
  speed = constrain(speed, 0, 255);
  motorsEnable(); 
  setMotorsPWM(speed, speed);
  sensors.speed_cms = (speed / 255.0f) * 40.0f; 
}

void driveBackward(int speed=180) { 
  speed = constrain(speed, 0, 255);
  motorsEnable(); 
  setMotorsPWM(-speed, -speed);
  sensors.speed_cms = -(speed / 255.0f) * 40.0f; 
}

void turnLeft(int speed=180)  { 
  speed = constrain(speed, 0, 255);
  motorsEnable();
  setMotorsPWM(-speed, speed); 
  sensors.speed_cms = 0; 
}

void turnRight(int speed=180) { 
  speed = constrain(speed, 0, 255);
  motorsEnable();
  setMotorsPWM(speed, -speed); 
  sensors.speed_cms = 0; 
}

void halt() {
  setMotorsPWM(0, 0);
  motorsDisable();
  sensors.speed_cms = 0;
}

// ═══════════════════════════════════════════════════════════════
//  NOZZLE CONTROL
// ═══════════════════════════════════════════════════════════════
void setNozzle(int angle) {
  angle = constrain(angle, NOZZLE_MIN, NOZZLE_MAX);
  nozzleServo.write(angle);
  sensors.nozzle_angle = angle;
}

void nozzleSweep(int fromAngle, int toAngle, int stepDelay=20) {
  if (fromAngle < toAngle) {
    for (int a = fromAngle; a <= toAngle; a += 5) { 
      setNozzle(a); 
      delay(stepDelay); 
    }
  } else {
    for (int a = fromAngle; a >= toAngle; a -= 5) { 
      setNozzle(a); 
      delay(stepDelay); 
    }
  }
}

// ═══════════════════════════════════════════════════════════════
//  PUMP CONTROL
// ═══════════════════════════════════════════════════════════════
void pumpOn()  { digitalWrite(PIN_PUMP, HIGH); sensors.pump_active = true; }
void pumpOff() { digitalWrite(PIN_PUMP, LOW);  sensors.pump_active = false; }

// ═══════════════════════════════════════════════════════════════
//  NEOPIXEL STATUS COLORS
// ═══════════════════════════════════════════════════════════════
void setStatus(uint8_t r, uint8_t g, uint8_t b) {
  neo.setPixelColor(0, neo.Color(r, g, b));
  neo.show();
}

void statusBooting()      { setStatus(0, 0, 255);   }
void statusConnecting()   { setStatus(255, 100, 0); }
void statusOnline()       { setStatus(0, 255, 0);   }
void statusFire()         { setStatus(255, 0, 0);   }
void statusSuppressing()  { setStatus(0, 100, 255); }
void statusInvestigating(){ setStatus(255, 255, 0); }
void statusHalt()         { setStatus(50, 0, 50);   }
void statusCalibrating()  { setStatus(0, 100, 100); }
void statusGPS()          { setStatus(100, 0, 255); }
void statusThermal()      { setStatus(255, 50, 150);}

// ═══════════════════════════════════════════════════════════════
//  BUZZER PATTERNS
// ═══════════════════════════════════════════════════════════════
void beepShort()  { tone(PIN_BUZZER, 2000, 100); }
void beepLong()   { tone(PIN_BUZZER, 1500, 500); }
void beepFire()   { 
  for(int i=0;i<3;i++){ 
    tone(PIN_BUZZER,2500,200); 
    delay(300); 
  } 
}
void beepSOS() {
  int dot=150, dash=450, gap=150;
  for(int i=0;i<3;i++){ tone(PIN_BUZZER,1800,dot); delay(dot+gap); }
  for(int i=0;i<3;i++){ tone(PIN_BUZZER,1800,dash); delay(dash+gap); }
  for(int i=0;i<3;i++){ tone(PIN_BUZZER,1800,dot); delay(dot+gap); }
}
void beepStartup() { 
  tone(PIN_BUZZER,1000,80); delay(120); 
  tone(PIN_BUZZER,1500,80); delay(120); 
  tone(PIN_BUZZER,2000,150); 
}
void beepGPS() { tone(PIN_BUZZER,1200,50); delay(100); tone(PIN_BUZZER,1800,50); }

// ═══════════════════════════════════════════════════════════════
//  GPS Functions
// ═══════════════════════════════════════════════════════════════
void readGPS() {
  while (gpsSerial.available() > 0) {
    gps.encode(gpsSerial.read());
  }
  
  if (gps.location.isValid()) {
    sensors.latitude   = gps.location.lat();
    sensors.longitude  = gps.location.lng();
    sensors.gps_valid  = true;
  }
  
  if (gps.altitude.isValid()) {
    sensors.altitude = gps.altitude.meters();
  }
  
  if (gps.satellites.isValid()) {
    sensors.satellites = gps.satellites.value();
  }
  
  if (gps.speed.isValid()) {
    sensors.speed_kmh = gps.speed.kmph();
  }
}

float calculateDistance(float lat1, float lon1, float lat2, float lon2) {
  // Haversine formula
  float dLat = (lat2 - lat1) * M_PI / 180.0f;
  float dLon = (lon2 - lon1) * M_PI / 180.0f;
  lat1 = lat1 * M_PI / 180.0f;
  lat2 = lat2 * M_PI / 180.0f;
  
  float a = sin(dLat/2.0f) * sin(dLat/2.0f) + 
            cos(lat1) * cos(lat2) * sin(dLon/2.0f) * sin(dLon/2.0f);
  float c = 2.0f * atan2(sqrt(a), sqrt(1.0f-a));
  return 6371000.0f * c;  // meters
}

float calculateBearing(float lat1, float lon1, float lat2, float lon2) {
  lat1 = lat1 * M_PI / 180.0f;
  lat2 = lat2 * M_PI / 180.0f;
  float dLon = (lon2 - lon1) * M_PI / 180.0f;
  
  float y = sin(dLon) * cos(lat2);
  float x = cos(lat1) * sin(lat2) - sin(lat1) * cos(lat2) * cos(dLon);
  float bearing = atan2(y, x) * 180.0f / M_PI;
  
  // Normalize to 0-360
  while (bearing < 0.0f) bearing += 360.0f;
  while (bearing >= 360.0f) bearing -= 360.0f;
  return bearing;
}

// ═══════════════════════════════════════════════════════════════
//  IMU (MPU6050) Functions
// ═══════════════════════════════════════════════════════════════
void initMPU6050() {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x6B);  // PWR_MGMT_1 register
  Wire.write(0);     // Wake up MPU6050
  if (Wire.endTransmission(true) != 0) {
    mpuAvailable = false;
    return;
  }

  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x75);  // WHO_AM_I
  if (Wire.endTransmission(false) != 0) {
    mpuAvailable = false;
    return;
  }
  if (Wire.requestFrom(MPU_ADDR, 1, true) != 1) {
    mpuAvailable = false;
    return;
  }
  uint8_t whoami = Wire.read();
  mpuAvailable = (whoami == 0x68 || whoami == 0x69);
  delay(100);
}

void readMPU6050() {
  if (!mpuAvailable) return;

  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x3B);
  if (Wire.endTransmission(false) != 0) return;
  if (Wire.requestFrom(MPU_ADDR, 14, true) != 14) return;
  
  int16_t AcX = Wire.read()<<8|Wire.read();
  int16_t AcY = Wire.read()<<8|Wire.read();
  int16_t AcZ = Wire.read()<<8|Wire.read();
  int16_t Tmp = Wire.read()<<8|Wire.read();
  int16_t GyX = Wire.read()<<8|Wire.read();
  int16_t GyY = Wire.read()<<8|Wire.read();
  int16_t GyZ = Wire.read()<<8|Wire.read();
  
  float accel_mag_sq = (float)AcX*AcX + (float)AcY*AcY + (float)AcZ*AcZ;
  if (accel_mag_sq < ACCEL_MIN_MAGNITUDE) return;
  
  sensors.pitch_deg = atan2(AcY, sqrt(AcX*AcX + AcZ*AcZ)) * 180.0f / M_PI;
  sensors.roll_deg  = atan2(AcX, sqrt(AcY*AcY + AcZ*AcZ)) * 180.0f / M_PI;
  
  float gyroZ_deg_s = GyZ / GYRO_SCALE;
  static unsigned long last_time = 0;
  unsigned long now = millis();
  float dt = (now - last_time) / 1000.0f;
  last_time = now;
  
  if (dt > HEADING_DT_MIN && dt < HEADING_DT_MAX) {
    sensors.heading_deg += gyroZ_deg_s * dt;
    while (sensors.heading_deg >= 360.0f) sensors.heading_deg -= 360.0f;
    while (sensors.heading_deg < 0.0f) sensors.heading_deg += 360.0f;
  }
  
  sensors.heading_deg = kalman_heading.update(sensors.heading_deg);
}

// ═══════════════════════════════════════════════════════════════
//  THERMAL CAMERA Functions
// ═══════════════════════════════════════════════════════════════
void readThermalCamera() {
  if (!thermalAvailable) return;

  float pixels[AMG88xx_PIXEL_ARRAY_SIZE];
  if (!thermalCam.readPixels(pixels)) {
    sensors.thermal_max = -100.0f;
    return;
  }
  
  if (AMG88xx_PIXEL_ARRAY_SIZE < 64) {
    sensors.thermal_max = -100.0f;
    return;
  }
  
  sensors.thermal_max = -100.0f;
  sensors.thermal_avg = 0.0f;
  int valid_count = 0;
  
  for(int i = 0; i < AMG88xx_PIXEL_ARRAY_SIZE; i++) {
    if (pixels[i] >= -20.0f && pixels[i] <= 100.0f) {
      if (pixels[i] > sensors.thermal_max) {
        sensors.thermal_max = pixels[i];
      }
      sensors.thermal_avg += pixels[i];
      valid_count++;
    }
  }
  
  if (valid_count > 0) {
    sensors.thermal_avg /= (float)valid_count;
  }
  
  // Center pixel region (indices 27,28,35,36)
  float center_sum = 0.0f;
  int center_count = 0;
  for (int idx : {27, 28, 35, 36}) {
    if (idx < AMG88xx_PIXEL_ARRAY_SIZE && pixels[idx] >= -20.0f && pixels[idx] <= 100.0f) {
      center_sum += pixels[idx];
      center_count++;
    }
  }
  sensors.thermal_center = (center_count > 0) ? (center_sum / (float)center_count) : 0.0f;
}

// ═══════════════════════════════════════════════════════════════
//  ULTRASONIC Sensor
// ═══════════════════════════════════════════════════════════════
int readUltrasonic() {
  digitalWrite(PIN_ULTRASONIC_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_ULTRASONIC_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_ULTRASONIC_TRIG, LOW);
  
  long duration = pulseIn(PIN_ULTRASONIC_ECHO, HIGH, 30000);
  if (duration == 0) return ULTRASONIC_MAX;  // Timeout = no obstacle
  return constrain((int)(duration * 0.034f / 2.0f), 0, ULTRASONIC_MAX);  // cm
}

// ═══════════════════════════════════════════════════════════════
//  BATTERY MONITORING
// ═══════════════════════════════════════════════════════════════
void readBattery() {
  static float prev_volt = 0;
  int adc = analogRead(PIN_BATTERY);
  float raw_volt = adc * (3.3f / 4095.0f) * 3.2f;
  
  sensors.battery_volt = 0.8f * prev_volt + 0.2f * raw_volt;
  prev_volt = sensors.battery_volt;
  
  sensors.battery_pct = ((sensors.battery_volt - BATTERY_MIN_VOLT) / (BATTERY_MAX_VOLT - BATTERY_MIN_VOLT)) * 100.0f;
  sensors.battery_pct = constrain(sensors.battery_pct, 0.0f, 100.0f);
}

// ═══════════════════════════════════════════════════════════════
//  PUMP CURRENT MONITORING
// ═══════════════════════════════════════════════════════════════
void readPumpCurrent() {
  if (!sensors.pump_active) {
    sensors.pump_current = 0;
    return;
  }
  
  static float prev_current = 0;
  int adc = analogRead(PIN_CURRENT);
  float voltage = adc * (3.3f / 4095.0f);
  
  float raw_current = (voltage - ACS712_OFFSET) / ACS712_SENSITIVITY;
  raw_current = abs(raw_current);
  
  sensors.pump_current = 0.7f * prev_current + 0.3f * raw_current;
  prev_current = sensors.pump_current;
  
  sensors.pump_current = constrain(sensors.pump_current, 0.0f, 25.0f);
}

// ═══════════════════════════════════════════════════════════════
//  READ ALL SENSORS
// ═══════════════════════════════════════════════════════════════
void readSensors() {
  static unsigned long last_dht_read = 0;
  unsigned long now = millis();
  
  if (now - last_dht_read >= DHT_READ_INTERVAL) {
    last_dht_read = now;
    float t = dht.readTemperature();
    float h = dht.readHumidity();
    if (!isnan(t) && t >= -40.0f && t <= 80.0f) {
      sensors.temperature = kalman_temperature.update(t);
    }
    if (!isnan(h) && h >= 0.0f && h <= 100.0f) {
      sensors.humidity = h;
    }
  }
  
  // MQ2 — Smoke
  sensors.smoke_level = analogRead(PIN_MQ2_AO);
  sensors.mq2_alert   = (digitalRead(PIN_MQ2_DO) == LOW);
  
  // IR Flame
  sensors.flame = (digitalRead(PIN_FLAME) == LOW);
  
  // VL53L0X LIDAR
  if (lidarAvailable) {
    VL53L0X_RangingMeasurementData_t measure;
    lidar.rangingTest(&measure, false);
    sensors.lidar_dist_mm = (measure.RangeStatus != 4)
      ? (int)measure.RangeMilliMeter
      : LIDAR_MAX_RANGE;
  } else {
    sensors.lidar_dist_mm = LIDAR_MAX_RANGE;
  }
  
  // Ultrasonic
  sensors.ultrasonic_cm = readUltrasonic();
  
  // IMU
  readMPU6050();
  
  // GPS
  readGPS();
  
  // Thermal camera (if fire detected or investigating)
  if (sensors.fire_confidence > 0.3 || currentState == STATE_THERMAL_SCAN) {
    readThermalCamera();
  }
  
  // Battery
  readBattery();
  
  // Pump current
  if (sensors.pump_active) {
    readPumpCurrent();
  }
  
  // WiFi & System
  sensors.rssi = WiFi.RSSI();
  sensors.uptime_s = millis() / 1000;
  sensors.heap_free = ESP.getFreeHeap();
}

// ═══════════════════════════════════════════════════════════════
//  FIRE CONFIDENCE CALCULATION (Enhanced with Thermal)
// ═══════════════════════════════════════════════════════════════
void calcFireConfidence() {
  float smoke_norm = constrain((float)sensors.smoke_level / 4095.0f, 0.0f, 1.0f);
  float temp_norm  = constrain((sensors.temperature - TEMP_BASELINE) / TEMP_SCALE, 0.0f, 1.0f);
  float thermal_norm = constrain((sensors.thermal_max - THERMAL_BASELINE) / THERMAL_SCALE, 0.0f, 1.0f);
  
  float raw = (sensors.flame          ? 0.35f : 0.0f)
            + (sensors.mq2_alert      ? 0.15f : 0.0f)
            + (smoke_norm             * 0.15f)
            + (temp_norm              * 0.10f)
            + (sensors.cam_confidence * 0.15f)
            + (thermal_norm           * 0.10f);
  
  sensors.fire_confidence = kalman_fire.update(raw);
  sensors.fire_alert      = (sensors.fire_confidence >= FIRE_CONF_THRESHOLD);
}

// ═══════════════════════════════════════════════════════════════
//  READ ESP32-CAM DATA
// ═══════════════════════════════════════════════════════════════
void readCamData() {
  if (camSerial.available() <= 0) return;
  
  String line = camSerial.readStringUntil('\n');
  line.trim();
  
  if (line.startsWith("FIRE:")) {
    sensors.cam_fire = (line.length() > 5 && line.charAt(5) == '1');
    if (line.length() > 7) {
      sensors.cam_confidence = constrain(line.substring(7).toFloat(), 0.0f, 1.0f);
    }
  } else if (line.startsWith("CLEAR")) {
    sensors.cam_fire = false;
    sensors.cam_confidence = 0.0f;
  }
}

// ═══════════════════════════════════════════════════════════════
//  NAVIGATION TO TARGET
// ═══════════════════════════════════════════════════════════════
void navigateToTarget() {
  if (!sensors.gps_valid || (sensors.target_lat == 0.0f && sensors.target_lon == 0.0f)) return;
  
  // Calculate distance and bearing only once per call
  sensors.distance_to_target = calculateDistance(
    sensors.latitude, sensors.longitude,
    sensors.target_lat, sensors.target_lon
  );
  
  if (sensors.distance_to_target < 2.0f) {  // Within 2 meters
    halt();
    currentState = STATE_HALT;
    beepShort();
    return;
  }
  
  sensors.bearing_to_target = calculateBearing(
    sensors.latitude, sensors.longitude,
    sensors.target_lat, sensors.target_lon
  );
  
  // PID heading control with normalized error
  float heading_error = sensors.bearing_to_target - sensors.heading_deg;
  
  // Normalize to -180 to +180
  while (heading_error > 180.0f) heading_error -= 360.0f;
  while (heading_error < -180.0f) heading_error += 360.0f;
  
  float correction = heading_pid.compute(0.0f, heading_error);
  driveWithHeading(180, correction);
}

// ═══════════════════════════════════════════════════════════════
//  STATE MACHINE (Enhanced)
// ═══════════════════════════════════════════════════════════════
void updateStateMachine() {
  // Watchdog feed
  esp_task_wdt_reset();
  
  // Critical battery check
  if (sensors.battery_pct < 15 && currentState != STATE_RETURN_TO_BASE) {
    Serial.println("[CRITICAL] Low battery! Returning to base!");
    beepSOS();
    currentState = STATE_RETURN_TO_BASE;
    return;
  }
  
  switch (currentState) {
    
    case STATE_PATROL:
      statusOnline();
      
      // Obstacle detection with safety margin
      if ((lidarAvailable && sensors.lidar_dist_mm < OBSTACLE_THRESHOLD) || 
          sensors.ultrasonic_cm < 25) {
        halt();
        currentState = STATE_AVOID;
        return;
      }
      
      // Fire detection routine (confidence range check)
      if (sensors.fire_confidence > 0.35f && sensors.fire_confidence < FIRE_CONF_THRESHOLD) {
        halt();
        currentState = STATE_THERMAL_SCAN;
        return;
      }
      
      // Fire alert
      if (sensors.fire_alert) {
        halt();
        pumpOn();
        beepFire();
        currentState = STATE_SUPPRESS;
        return;
      }
      
      // Normal patrol with heading correction
      float patrol_correction = heading_pid.compute(targetHeading, sensors.heading_deg);
      driveWithHeading(160, patrol_correction);
      break;
    
    case STATE_THERMAL_SCAN:
      statusThermal();
      halt();
      readThermalCamera();
      
      if (sensors.thermal_max > 50) {  // Hot spot detected
        Serial.printf("[THERMAL] Hot spot: %.1f°C\n", sensors.thermal_max);
        currentState = STATE_INVESTIGATE;
      } else if (sensors.fire_confidence < 0.25) {
        currentState = STATE_PATROL;
      }
      delay(500);
      break;
    
    case STATE_INVESTIGATE:
      statusInvestigating();
      halt();
      turnLeft(120);
      delay(400);
      halt();
      delay(200);
      readSensors();
      readThermalCamera();
      calcFireConfidence();
      
      if (sensors.fire_alert) {
        pumpOn();
        beepFire();
        currentState = STATE_SUPPRESS;
      } else if (sensors.fire_confidence < 0.20f) {
        currentState = STATE_PATROL;
      }
      break;
    
    case STATE_SUPPRESS:
    {
      statusSuppressing();
      halt();
      pumpOn();
      
      static unsigned long suppress_start = 0;
      if (suppress_start == 0) suppress_start = millis();
      
      unsigned long elapsed = millis() - suppress_start;
      float sweep_rad = elapsed / 500.0f;  // Normalized sweep parameter
      int sweepAngle = NOZZLE_CENTER + (int)(45.0f * sin(sweep_rad));
      setNozzle(sweepAngle);
      
      // Overcurrent protection
      if (sensors.pump_current > 15.0f) {
        pumpOff();
        Serial.println("[SAFETY] Pump overcurrent! Halting.");
        beepLong();
        currentState = STATE_HALT;
        suppress_start = 0;
        return;
      }
      
      // Fire suppression complete
      if (!sensors.fire_alert && sensors.fire_confidence < 0.25f) {
        pumpOff();
        setNozzle(NOZZLE_CENTER);
        beepShort();
        currentState = STATE_PATROL;
        suppress_start = 0;
      }
      break;
    }
    
    case STATE_AVOID:
      statusInvestigating();
      halt();
      delay(300);
      driveBackward(180);
      delay(600);
      
      // Smart turn direction based on sensor data
      // (Could add multiple ultrasonic sensors for 360° awareness)
      turnRight(160);
      delay(500);
      halt();
      currentState = STATE_PATROL;
      break;
    
    case STATE_GPS_ACQUIRE:
    {
      statusGPS();
      halt();
      readGPS();
      
      if (sensors.satellites >= 4) {
        beepGPS();
        Serial.printf("[GPS] Lock acquired: %.6f, %.6f (%d sats)\n",
          sensors.latitude, sensors.longitude, sensors.satellites);
        currentState = STATE_PATROL;
        return;
      }
      
      static unsigned long gps_start = 0;
      if (gps_start == 0) gps_start = millis();
      
      if ((millis() - gps_start) > GPS_TIMEOUT_MS) {
        Serial.println("[GPS] Timeout, continuing without lock");
        currentState = STATE_PATROL;
        gps_start = 0;
      } else {
        delay(500);
      }
      break;
    }
    
    case STATE_RETURN_TO_BASE:
      statusOnline();
      
      if (sensors.gps_valid && sensors.target_lat != 0) {
        navigateToTarget();
      } else {
        // Fallback: simple backward drive
        driveBackward(160);
      }
      break;
    
    case STATE_HALT:
      statusHalt();
      halt();
      break;
    
    case STATE_SOS:
      statusFire();
      halt();
      beepSOS();
      break;
    
    case STATE_CALIBRATE:
      statusCalibrating();
      halt();
      kalman_fire.reset();
      kalman_heading.reset();
      kalman_temperature.reset();
      setNozzle(90);
      pumpOff();
      delay(2000);
      currentState = STATE_GPS_ACQUIRE;  // Acquire GPS before patrol
      break;
    
    default:
      currentState = STATE_PATROL;
      break;
  }
}

// ═══════════════════════════════════════════════════════════════
//  EXECUTE REMOTE COMMAND
// ═══════════════════════════════════════════════════════════════
void executeCommand(String cmd) {
  Serial.println("[CMD] " + cmd);
  
  if (cmd == "PUMP_ON") { 
    pumpOn();  
    currentState = STATE_SUPPRESS; 
  }
  else if (cmd == "PUMP_OFF") { 
    pumpOff(); 
    currentState = STATE_PATROL; 
  }
  else if (cmd == "HALT") { 
    halt();    
    currentState = STATE_HALT; 
  }
  else if (cmd == "PATROL") { 
    currentState = STATE_PATROL; 
  }
  else if (cmd == "INVESTIGATE") { 
    currentState = STATE_INVESTIGATE; 
  }
  else if (cmd == "SUPPRESS") { 
    pumpOn();  
    currentState = STATE_SUPPRESS; 
  }
  else if (cmd == "RETURN_TO_BASE") { 
    currentState = STATE_RETURN_TO_BASE; 
  }
  else if (cmd == "FORWARD") { 
    driveForward(200);  
    delay(300); 
    halt(); 
  }
  else if (cmd == "BACKWARD") { 
    driveBackward(180); 
    delay(300); 
    halt(); 
  }
  else if (cmd == "LEFT") { 
    turnLeft(180);  
    delay(300); 
    halt(); 
  }
  else if (cmd == "RIGHT") { 
    turnRight(180); 
    delay(300); 
    halt(); 
  }
  else if (cmd == "NOZZLE_LEFT") { 
    setNozzle(sensors.nozzle_angle - 20); 
  }
  else if (cmd == "NOZZLE_RIGHT") { 
    setNozzle(sensors.nozzle_angle + 20); 
  }
  else if (cmd == "NOZZLE_CENTER") { 
    setNozzle(NOZZLE_CENTER); 
  }
  else if (cmd == "CALIBRATE") { 
    currentState = STATE_CALIBRATE; 
  }
  else if (cmd == "REBOOT") { 
    delay(500); 
    ESP.restart(); 
  }
  else if (cmd == "SOS") { 
    currentState = STATE_SOS; 
    beepSOS(); 
  }
  else if (cmd == "GPS_ACQUIRE") { 
    currentState = STATE_GPS_ACQUIRE; 
  }
  else if (cmd == "THERMAL_SCAN") { 
    currentState = STATE_THERMAL_SCAN; 
  }
  else if (cmd == "EMERGENCY") { 
    halt(); 
    pumpOff(); 
    currentState = STATE_HALT; 
    beepLong(); 
  }
  else if (cmd.startsWith("TARGET:")) {
    // Parse "TARGET:28.6139,77.2090"
    int comma = cmd.indexOf(',');
    if (comma > 7) {
      sensors.target_lat = cmd.substring(7, comma).toFloat();
      sensors.target_lon = cmd.substring(comma + 1).toFloat();
      if (sensors.target_lat != 0 && sensors.target_lon != 0) {
        Serial.printf("[NAV] Target: %.6f, %.6f\n", sensors.target_lat, sensors.target_lon);
        currentState = STATE_RETURN_TO_BASE;
      }
    }
  }
}

// ═══════════════════════════════════════════════════════════════
//  SEND TELEMETRY
// ═══════════════════════════════════════════════════════════════
void sendTelemetry() {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[WIFI] Not connected");
    return;
  }
  
  HTTPClient http;
  String url = String(API_SERVER) + "/api/sensor";
  http.begin(url);
  http.addHeader("Content-Type", "application/json");
  http.setTimeout(3000);
  
  // Build comprehensive JSON (optimized buffer size)
  DynamicJsonDocument doc(640);
  doc["node_id"]          = NODE_ID;
  doc["temperature"]      = sensors.temperature;
  doc["humidity"]         = sensors.humidity;
  doc["smoke_level"]      = sensors.smoke_level;
  doc["mq2_alert"]        = sensors.mq2_alert;
  doc["flame"]            = sensors.flame;
  doc["fire_alert"]       = sensors.fire_alert;
  doc["fire_confidence"]  = sensors.fire_confidence;
  doc["pump_active"]      = sensors.pump_active;
  doc["pump_current"]     = sensors.pump_current;
  doc["lidar_dist_mm"]    = sensors.lidar_dist_mm;
  doc["ultrasonic_cm"]    = sensors.ultrasonic_cm;
  doc["nozzle_angle"]     = sensors.nozzle_angle;
  doc["robot_state"]      = stateNames[(int)currentState];
  doc["cam_fire"]         = sensors.cam_fire;
  doc["cam_confidence"]   = sensors.cam_confidence;
  doc["thermal_max"]      = sensors.thermal_max;
  doc["thermal_avg"]      = sensors.thermal_avg;
  doc["heading_deg"]      = sensors.heading_deg;
  doc["pitch_deg"]        = sensors.pitch_deg;
  doc["roll_deg"]         = sensors.roll_deg;
  doc["latitude"]         = sensors.latitude;
  doc["longitude"]        = sensors.longitude;
  doc["altitude"]         = sensors.altitude;
  doc["satellites"]       = sensors.satellites;
  doc["speed_kmh"]        = sensors.speed_kmh;
  doc["gps_valid"]        = sensors.gps_valid;
  doc["rssi"]             = sensors.rssi;
  doc["uptime_s"]         = sensors.uptime_s;
  doc["battery_volt"]     = sensors.battery_volt;
  doc["battery_pct"]      = sensors.battery_pct;
  doc["speed_cms"]        = sensors.speed_cms;
  doc["heap_free"]        = sensors.heap_free;
  doc["city"]             = CITY;
  doc["firmware_ver"]     = "MkIII-Enhanced-4.0.0";
  
  String body;
  serializeJson(doc, body);
  
  int httpCode = http.POST(body);
  
  if (httpCode == 200) {
    String resp = http.getString();
    DynamicJsonDocument respDoc(256);
    DeserializationError err = deserializeJson(respDoc, resp);
    if (!err && respDoc.containsKey("command")) {
      const char* cmd = respDoc["command"];
      if (cmd) executeCommand(String(cmd));
    }
    Serial.println("[API] Telemetry OK");
  } else {
    Serial.printf("[API] Error: %d\n", httpCode);
  }
  
  http.end();
}

// ═══════════════════════════════════════════════════════════════
//  SETUP
// ═══════════════════════════════════════════════════════════════
void setup() {
  Serial.begin(115200);
  Serial.println("\n╔══════════════════════════════════════════════════════╗");
  Serial.println("║  TRINETRA AEGIS III — ENHANCED FIRMWARE              ║");
  Serial.println("║  GPS · IMU · Thermal · PID · Kalman · Watchdog       ║");
  Serial.println("╚══════════════════════════════════════════════════════╝");
  
  // Watchdog timer
  initWatchdog();
  
  // GPIO Setup
  pinMode(PIN_MQ2_DO,  INPUT);
  pinMode(PIN_FLAME,   INPUT_PULLUP);
  pinMode(PIN_PUMP,    OUTPUT);
  pinMode(PIN_BUZZER,  OUTPUT);
  pinMode(PIN_STBY,    OUTPUT);
  pinMode(PIN_AIN1,    OUTPUT);
  pinMode(PIN_AIN2,    OUTPUT);
  pinMode(PIN_BIN1,    OUTPUT);
  pinMode(PIN_BIN2,    OUTPUT);
  pinMode(PIN_ULTRASONIC_TRIG, OUTPUT);
  pinMode(PIN_ULTRASONIC_ECHO, INPUT);
  pinMode(PIN_MPU_INT, INPUT);
  
  analogSetAttenuation(ADC_11db);
  
  halt();
  pumpOff();
  
  // NeoPixel
  neo.begin();
  neo.setBrightness(80);
  statusBooting();
  
  // DHT22
  dht.begin();
  Serial.println("[SENSOR] DHT22 initialized");
  
  // I2C
  Wire.begin(PIN_SDA, PIN_SCL);
  Wire.setClock(400000);  // 400kHz fast mode
  
  // VL53L0X LIDAR
  lidarAvailable = lidar.begin();
  if (!lidarAvailable) {
    Serial.println("[SENSOR] ⚠️  VL53L0X not found");
  } else {
    Serial.println("[SENSOR] ✅ VL53L0X ready");
  }
  
  // MPU6050 IMU
  initMPU6050();
  if (mpuAvailable) {
    Serial.println("[SENSOR] ✅ MPU6050 initialized");
  } else {
    Serial.println("[SENSOR] ⚠️  MPU6050 not found");
  }
  
  // AMG8833 Thermal Camera
  thermalAvailable = thermalCam.begin();
  if (thermalAvailable) {
    Serial.println("[SENSOR] ✅ AMG8833 thermal camera ready");
  } else {
    Serial.println("[SENSOR] ⚠️  AMG8833 not found");
  }
  
  // Servo
  nozzleServo.attach(PIN_SERVO, 500, 2400);
  setNozzle(90);
  Serial.println("[SERVO] Nozzle centered");
  
  // GPS
  gpsSerial.begin(9600, SERIAL_8N1, PIN_GPS_RX, PIN_GPS_TX);
  Serial.println("[GPS] NEO-6M initialized");
  
  // ESP32-CAM UART
  camSerial.begin(115200, SERIAL_8N1, PIN_CAM_RX, PIN_CAM_TX);
  Serial.println("[UART2] ESP32-CAM serial ready");
  
  // WiFi
  statusConnecting();
  Serial.print("[WIFI] Connecting to: ");
  Serial.println(WIFI_SSID);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  WiFi.setAutoReconnect(true);
  WiFi.setAutoConnect(true);
  
  int attempts = 0;
  const int MAX_ATTEMPTS = 30;
  while (WiFi.status() != WL_CONNECTED && attempts < MAX_ATTEMPTS) {
    delay(500);
    Serial.print(".");
    attempts++;
  }
  
  if (WiFi.status() == WL_CONNECTED) {
    Serial.println();
    Serial.print("[WIFI] Connected: ");
    Serial.println(WiFi.localIP());
    statusOnline();
    beepStartup();
  } else {
    Serial.println("\n[WIFI] Failed");
    statusHalt();
  }
  
  Serial.println("[SYSTEM] Starting calibration...");
  currentState = STATE_CALIBRATE;
  
  Serial.println("[SYSTEM] ✅ All systems ready");
  Serial.printf("[MEMORY] Free heap: %d bytes\n", ESP.getFreeHeap());
}

// ═══════════════════════════════════════════════════════════════
//  MAIN LOOP
// ═══════════════════════════════════════════════════════════════
void loop() {
  static unsigned long lastTelemetry = 0;
  static unsigned long lastSensor    = 0;
  static unsigned long lastDebug     = 0;
  
  unsigned long now = millis();
  
  // Read sensors every 500ms
  if (now - lastSensor >= 500) {
    lastSensor = now;
    readSensors();
    readCamData();
    calcFireConfidence();
  }
  
  // Run state machine
  updateStateMachine();
  
  // Send telemetry
  if (now - lastTelemetry >= (unsigned long)REPORT_INTERVAL_MS) {
    lastTelemetry = now;
    sendTelemetry();
  }
  
  // Serial debug every 5s
  if (now - lastDebug >= 5000) {
    lastDebug = now;
    const char* state = stateNames[(int)currentState].c_str();
    Serial.printf("[%s] T:%.1f°C H:%d%% Smoke:%d Flame:%d Fire:%.0f%% Sats:%d Bat:%.1fV(%d%%) "
                  "HDG:%.0f° Pump:%.1fA Heap:%dkB\n",
      state,
      sensors.temperature, (int)sensors.humidity,
      sensors.smoke_level, sensors.flame,
      sensors.fire_confidence * 100.0f,
      sensors.satellites,
      sensors.battery_volt, (int)sensors.battery_pct,
      sensors.heading_deg,
      sensors.pump_current,
      sensors.heap_free / 1024);
  }
  
  delay(20);
}

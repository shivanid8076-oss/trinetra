# 🔥 TRINETRA AEGIS Mark III — Autonomous Fire Fighting Robot System

<div align="center">

![TRINETRA](https://img.shields.io/badge/TRINETRA-AEGIS_Mark_III-ff3000?style=for-the-badge)
![Status](https://img.shields.io/badge/Status-Production_Ready-00ff88?style=for-the-badge)
![License](https://img.shields.io/badge/License-MIT-0099cc?style=for-the-badge)

**Next-Generation Autonomous Fire Detection & Suppression Platform**  
*Powered by AI Vision, Multi-Sensor Fusion, and Swarm Intelligence*

</div>

---

## 🎯 Project Overview

TRINETRA AEGIS Mark III is a state-of-the-art autonomous firefighting robot system designed for rapid fire detection, intelligent assessment, and coordinated suppression. Built with military-grade reliability and advanced AI capabilities, it represents the cutting edge of robotic emergency response.

### ⚡ Core Capabilities

- **🔥 Autonomous Fire Detection** — Multi-modal sensor fusion (IR flame sensors, smoke detectors, thermal imaging, AI vision)
- **🤖 AI-Powered Vision** — Real-time YOLO object detection for fire/smoke classification
- **💧 Intelligent Suppression** — Auto-aiming water nozzle with servo control
- **🌐 Swarm Coordination** — Multi-robot mission planning and distributed task execution
- **📡 Real-Time Telemetry** — Live SSE streaming dashboard with <500ms latency
- **🗺️ Autonomous Navigation** — LIDAR-based obstacle avoidance and path planning
- **🧠 Predictive Intelligence** — Fire spread modeling with environmental factor analysis
- **🚨 Multi-Channel Alerts** — SMS, Discord, Telegram, Email notifications

---

## 🛠️ Hardware Architecture

### 🤖 Robot Components (Per Unit)

| Component | Model | Purpose | Interface |
|-----------|-------|---------|-----------|
| **Main Controller** | ESP32-S3 N16R8 | Central processing & coordination | WiFi, UART, I2C, GPIO |
| **Vision Module** | ESP32-CAM (OV2640) | AI fire detection + streaming | UART2 to ESP32-S3 |
| **Temperature & Humidity** | DHT22 | Environmental monitoring | GPIO 4 (digital) |
| **Smoke Detector** | MQ2 Gas Sensor | PPM smoke/gas detection | GPIO 7 (analog) + 6 (digital) |
| **Flame Sensor** | IR Flame Detector | Direct flame detection | GPIO 5 (digital, active LOW) |
| **LIDAR** | VL53L0X ToF | Obstacle avoidance (50mm-2000mm) | I2C (SDA=21, SCL=47) |
| **Motor Driver** | TB6612FNG Dual H-Bridge | 4WD control | GPIO 38-46 (PWM + direction) |
| **Water Pump** | 12V DC Submersible | Fire suppression | GPIO 15 via IRLZ44N MOSFET |
| **Servo Nozzle** | SG90 Micro Servo | Auto-aiming suppression | GPIO 16 (PWM) |
| **Status LED** | WS2812B NeoPixel | Visual state indicator | GPIO 48 |
| **Buzzer** | Active Piezo | Audio alerts | GPIO 17 |
| **Chassis** | Aluminum 4WD Platform | Mechanical structure | — |
| **Power** | 3S LiPo (11.1V) + Buck Converters | 5V/3A + 3.3V regulators | — |

### ⚙️ Optional Advanced Sensors (Recommended)

- **GPS Module**: NEO-6M/7M for absolute positioning
- **IMU**: MPU6050 / BNO055 for precise orientation
- **Thermal Camera**: AMG8833 (8×8) or MLX90640 (32×24) for heat mapping
- **Ultrasonic Array**: HC-SR04 × 4 for 360° obstacle detection
- **Current Sensor**: ACS712 for pump monitoring
- **Battery Monitor**: Voltage divider on ADC for real-time battery percentage

---

## 📐 Detailed Wiring Diagram

### ESP32-S3 Main Controller Pinout

```
╔══════════════════════════════════════════════════════════════════════════╗
║                    ESP32-S3 DevKitC-1 N16R8 Connections                  ║
╠══════════════════════════════════════════════════════════════════════════╣
║  GPIO  │ Function              │ Component         │ Notes               ║
╠════════╪═══════════════════════╪═══════════════════╪═════════════════════╣
║  4     │ DHT22 Data            │ DHT22 OUT         │ 10kΩ pullup to 3.3V ║
║  5     │ IR Flame Sensor       │ IR Flame DO       │ INPUT_PULLUP (LOW=🔥)║
║  6     │ MQ2 Digital Out       │ MQ2 DOUT          │ LOW = smoke alert   ║
║  7     │ MQ2 Analog Out        │ MQ2 AOUT          │ ADC1 (0-4095)       ║
║  8     │ UART2 TX → CAM RX     │ ESP32-CAM RX      │ 115200 baud         ║
║  15    │ Water Pump (MOSFET)   │ IRLZ44N Gate      │ 10kΩ pulldown       ║
║  16    │ Servo PWM             │ SG90 Signal       │ 50Hz (500-2400µs)   ║
║  17    │ Buzzer                │ Piezo +           │ 3.3V compatible     ║
║  18    │ UART2 RX ← CAM TX     │ ESP32-CAM TX      │ 115200 baud         ║
║  21    │ I2C SDA               │ VL53L0X SDA       │ 4.7kΩ pullup        ║
║  38    │ TB6612 STBY           │ Motor Driver STBY │ HIGH = enabled      ║
║  39-42 │ TB6612 AIN1/2, BIN1/2 │ Motor Direction   │ Digital H-bridge    ║
║  45-46 │ TB6612 PWMA/B         │ Motor Speed       │ 0-255 PWM           ║
║  47    │ I2C SCL               │ VL53L0X SCL       │ 4.7kΩ pullup        ║
║  48    │ NeoPixel Data         │ WS2812B DIN       │ 300Ω series resistor║
║  3V3   │ Power (sensors)       │ DHT, LIDAR, Neo   │ Max 500mA total     ║
║  GND   │ Common Ground         │ All components    │                     ║
╚══════════════════════════════════════════════════════════════════════════╝
```

### ESP32-CAM Module Connections

```
ESP32-CAM (AI Thinker) → ESP32-S3:
  TX (GPIO1)  →  GPIO 18 (UART2 RX)
  RX (GPIO3)  →  GPIO 8  (UART2 TX)
  5V          →  5V Buck Converter Output (NOT 3.3V!)
  GND         →  Common Ground

IMPORTANT: ESP32-CAM requires 5V supply with at least 500mA!
Upload Mode: GPIO0 → GND during power-on, then remove jumper
```

### TB6612FNG Motor Driver Connections

```
ESP32-S3 Side:          TB6612FNG Side:
  GPIO 38 → STBY          VM   → 5V (motors)
  GPIO 39 → AIN1          VCC  → 3.3V (logic)
  GPIO 40 → AIN2          GND  → Common GND
  GPIO 45 → PWMA          AO1  → Left Motor +
  GPIO 41 → BIN1          AO2  → Left Motor -
  GPIO 42 → BIN2          BO1  → Right Motor +
  GPIO 46 → PWMB          BO2  → Right Motor -
```

### Water Pump Circuit (MOSFET)

```
GPIO 15 → 10kΩ → IRLZ44N Gate
                 ↓
              Source → GND
              Drain  → Water Pump (-)
              
Water Pump (+) → 11.1V LiPo
Flyback Diode: 1N4007 across pump (cathode to +12V)
```

---

## 🚀 Quick Start Guide

### 1️⃣ Hardware Assembly

1. **Mount ESP32-S3** on main PCB/breadboard
2. **Connect all sensors** following pinout table above
3. **Wire motor driver** with proper polarity
4. **Install water pump** with MOSFET and flyback diode
5. **Attach servo** to pan-tilt mechanism
6. **Mount ESP32-CAM** with clear field of view (15° down angle)
7. **Connect power** — 3S LiPo with 5V/3A and 3.3V/1A buck converters
8. **Add emergency kill switch** on main power rail

### 2️⃣ Software Installation

#### Backend Server (Python)

```bash
cd backend
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # Linux/Mac
pip install -r requirements.txt
```

#### Configure Environment

```bash
cp .env.example .env
# Edit .env with your API keys and WiFi credentials
```

#### ESP32-S3 Firmware (Arduino IDE)

1. Install **Arduino IDE 2.x**
2. Add ESP32 board support: `https://raw.githubusercontent.com/espressif/arduino-esp32/gh-pages/package_esp32_index.json`
3. Install required libraries:
   - ArduinoJson ≥ 7.0.0
   - DHT sensor library ≥ 1.4.4
   - Adafruit VL53L0X
   - ESP32Servo
   - Adafruit NeoPixel
4. Select board: **ESP32S3 Dev Module**
5. Configure settings:
   - Flash Mode: QIO 80MHz
   - Flash Size: 16MB
   - PSRAM: OPI PSRAM
   - Partition: 16M Flash (3MB APP)
   - CPU: 240MHz
6. Edit WiFi credentials in `trinetra_main.ino`
7. Upload firmware

#### ESP32-CAM Firmware (Arduino IDE)

1. Board: **AI Thinker ESP32-CAM**
2. Partition: **Huge APP (3MB No OTA)**
3. Connect FTDI adapter (GPIO0 → GND for upload mode)
4. Edit WiFi + API server IP in `esp32cam_companion.ino`
5. Upload firmware
6. Remove GPIO0 jumper and press reset

### 3️⃣ Launch System

#### Windows
```bash
START.bat
```

#### Manual Launch
```bash
cd backend
python api_server.py
```

Open browser: `http://localhost:5000`

---

## 📊 API Documentation

### Core Endpoints

#### Telemetry Ingestion
```http
POST /api/sensor
Content-Type: application/json
X-API-Key: your_api_key

{
  "node_id": "AEGIS-01",
  "temperature": 32.5,
  "humidity": 45.2,
  "smoke_level": 1850,
  "mq2_alert": false,
  "flame": true,
  "fire_confidence": 0.87,
  "lidar_dist_mm": 450,
  "pump_active": true,
  "nozzle_angle": 75,
  "robot_state": "SUPPRESS",
  "latitude": 28.6139,
  "longitude": 77.2090
}
```

#### Command Robot
```http
POST /api/command/AEGIS-01
Content-Type: application/json
X-API-Key: your_api_key

{
  "command": "PUMP_ON"
}
```

**Valid Commands**: `PUMP_ON`, `PUMP_OFF`, `HALT`, `PATROL`, `FORWARD`, `BACKWARD`, `LEFT`, `RIGHT`, `NOZZLE_LEFT`, `NOZZLE_RIGHT`, `SUPPRESS`, `INVESTIGATE`, `CALIBRATE`, `REBOOT`, `SOS`

#### Real-Time Stream (SSE)
```javascript
const sse = new EventSource('/api/stream');
sse.addEventListener('telemetry', (e) => {
  const data = JSON.parse(e.data);
  console.log('Fire confidence:', data.fire_confidence);
});
```

#### Swarm Mission
```http
POST /api/swarm/mission
{
  "type": "SEARCH_AND_SUPPRESS",
  "target_lat": 28.6139,
  "target_lon": 77.2090,
  "nodes": ["AEGIS-01", "AEGIS-02"]
}
```

Full API reference: See `/api/health` for all available endpoints.

---

## 🧠 State Machine Logic

```
BOOT → CALIBRATE → PATROL ⇄ INVESTIGATE ⇄ SUPPRESS
                      ↓            ↓           ↓
                   AVOID  ←  RETURN_TO_BASE  SOS
                      ↓
                   HALT
```

### State Descriptions

- **BOOT**: System initialization
- **CALIBRATE**: Sensor warmup + Kalman filter reset
- **PATROL**: Autonomous fire search at 160 PWM
- **INVESTIGATE**: Detected smoke/low fire confidence → turn and scan
- **SUPPRESS**: High fire confidence → pump ON + nozzle sweep
- **AVOID**: Obstacle detected (LIDAR < 250mm) → backup and turn
- **HALT**: Emergency stop
- **SOS**: Critical failure → beep SOS pattern
- **RETURN_TO_BASE**: Mission complete → navigate home

---

## 🔬 Advanced Features

### Multi-Sensor Fusion Algorithm

**Fire Confidence Calculation**:
```python
fire_confidence = kalman_filter(
    flame_sensor × 0.45 +
    mq2_digital × 0.20 +
    smoke_analog_normalized × 0.20 +
    temp_normalized × 0.10 +
    yolo_confidence × 0.05
)
```

### Predictive Fire Spread Model

Based on **Rothermel Fire Spread Equation** with environmental factors:

```
spread_rate = base_rate × moisture_factor × wind_factor × slope_factor
```

Predictions generated for 5, 15, 30, 60 minutes ahead.

### YOLO Object Detection

Supported models: `yolo11n.pt`, `yolov8n.pt`, custom-trained fire models

Classes detected: fire, smoke, flame, person (evacuation detection)

Real-time inference on both ESP32-CAM (edge) and server (cloud)

---

## 🔐 Security Best Practices

1. **Change default API key** in `.env`
2. **Use HTTPS** in production (add reverse proxy like Nginx)
3. **Enable firewall** rules to restrict API access
4. **Rotate credentials** periodically
5. **Monitor audit trail**: `/api/audit`
6. **Rate limiting** enforced by default (120 req/min per IP)

---

## 🐛 Troubleshooting

### ESP32-S3 won't connect to WiFi
- Verify SSID/password in code
- Check 2.4GHz band (ESP32 doesn't support 5GHz)
- Try static IP if DHCP fails

### ESP32-CAM keeps rebooting
- **Power issue**: Camera needs 5V @ 500mA minimum
- Use separate power supply or larger buck converter
- Add 1000µF capacitor near ESP32-CAM VCC

### "YOLO model not found" error
- Download model: `yolo11n.pt` from Ultralytics
- Place in `backend/` folder
- Or auto-download: first API call will fetch it

### Smoke sensor always triggered
- Run calibration in clean air
- Adjust `SMOKE_BASELINE` in code (default=400)
- MQ2 requires 24-48h burn-in period

### LIDAR not detected
- Check I2C pullup resistors (4.7kΩ required)
- Verify VL53L0X address: 0x29
- Try I2C scanner sketch first

---

## 📈 Performance Benchmarks

- **Fire Detection Latency**: <1.2 seconds (sensor → alert)
- **Suppression Response**: <3 seconds (alert → pump activation)
- **Navigation Loop**: 50Hz (20ms cycle time)
- **Telemetry Rate**: 0.5 Hz (2000ms interval, configurable)
- **Camera FPS**: 1 fps (QVGA JPEG, adjustable)
- **Dashboard Latency**: <500ms (SSE real-time updates)
- **WiFi Range**: ~50m outdoors, ~20m indoors
- **Battery Life**: ~60 minutes continuous patrol (3S 2200mAh)

---

## 🛡️ Safety Warnings

⚠️ **CRITICAL SAFETY GUIDELINES** ⚠️

1. **Never leave robot unattended** during testing
2. **Keep fire extinguisher nearby**
3. **Test water pump outdoors** first
4. **Use emergency kill switch** during development
5. **Monitor battery temperature** — LiPos can ignite if damaged
6. **Follow local fire codes** — this is experimental equipment
7. **Notify authorities** before large-scale testing

---

## 📜 License

MIT License — Free for academic, research, and commercial use.

---

## 👥 Contributors

Developed for IIT Kanpur Hackathon 2026  
Built with ❤️ by the TRINETRA team

---

## 📞 Support

- **Issues**: [GitHub Issues](https://github.com/yourrepo)
- **Docs**: [Wiki](https://github.com/yourrepo/wiki)
- **Discord**: [Community Server](https://discord.gg/yourserver)

---

**TRINETRA AEGIS Mark III** — *The Next Generation of Autonomous Fire Response*

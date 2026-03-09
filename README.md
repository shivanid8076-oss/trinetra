# TRINETRA Mark III

Autonomous fire-detection and suppression platform with:
- ESP32-S3 robot controller firmware
- ESP32-CAM companion firmware
- Python Flask backend API and command server
- Browser-based command center dashboard

## Project Layout

```text
trinetra_markii/
  backend/
    api_server.py
    requirements.txt
    test_system.py
  docs/
    hardware_config.json
  firmware/
    esp32s3_main/
      trinetra_main_enhanced.ino
    esp32cam/
      esp32cam_companion_enhanced.ino
  frontend/
    web_app.html
```

## Core Components

1. `trinetra_markii/backend/api_server.py`
- Ingests telemetry from robot nodes (`/api/sensor`)
- Stores telemetry, alerts, incidents, and command history in SQLite (`trinetra_markii.db`)
- Exposes command, analytics, swarm, export, and health APIs
- Streams real-time events over Server-Sent Events (`/api/stream`)

2. `trinetra_markii/firmware/esp32s3_main/trinetra_main_enhanced.ino`
- Main robot control firmware (state machine, sensors, motors, pump, navigation)
- Sends telemetry and pulls commands from backend

3. `trinetra_markii/firmware/esp32cam/esp32cam_companion_enhanced.ino`
- Captures and uploads camera frames to backend (`/api/video/frame`)
- Includes adaptive JPEG quality and reconnect logic

4. `trinetra_markii/frontend/web_app.html`
- Browser dashboard for monitoring, map view, charts, alerts, and command/control

## Prerequisites

- Python 3.10+
- Windows PowerShell (or any shell)
- Arduino IDE 2.x (for firmware)
- ESP32 board package in Arduino IDE
- Required hardware modules listed in `trinetra_markii/docs/hardware_config.json`

## Backend Setup (Windows)

From repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r .\trinetra_markii\backend\requirements.txt
```

If execution policy blocks activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

## Run Backend API

```powershell
cd .\trinetra_markii\backend
python .\api_server.py
```

Backend starts on `http://0.0.0.0:5000`.

Health check:

```powershell
curl http://localhost:5000/api/health
```

## Open Dashboard

Option 1 (recommended): open `trinetra_markii/frontend/web_app.html` in a browser.

Option 2 (if you want `/` from Flask to serve it): copy `trinetra_markii/frontend/web_app.html` into `trinetra_markii/backend/web_app.html`, then open `http://localhost:5000`.

## Configuration

### Backend environment variables

`trinetra_markii/backend/api_server.py` reads these variables (from system env and optional `.env`):

- `API_KEY` (default: `markii_demo_key`)
- `TWILIO_SID`, `TWILIO_AUTH`, `TWILIO_FROM`, `ALERT_PHONE`
- `DISCORD_WEBHOOK`
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
- `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USER`, `EMAIL_PASS`, `ALERT_EMAIL`
- `OPENAI_API_KEY`
- `OPENWEATHER_KEY`

### Firmware network settings

Update before flashing:
- `WIFI_SSID`
- `WIFI_PASSWORD`
- `API_SERVER` (example: `http://192.168.1.100:5000`)
- `NODE_ID`

Files:
- `trinetra_markii/firmware/esp32s3_main/trinetra_main_enhanced.ino`
- `trinetra_markii/firmware/esp32cam/esp32cam_companion_enhanced.ino`

## Key API Endpoints

Telemetry and status:
- `POST /api/sensor`
- `GET /api/nodes`
- `GET /api/nodes/<node_id>`
- `GET /api/history/<node_id>`
- `GET /api/summary`
- `GET /api/health`

Commands (API key required):
- `POST /api/command/<node_id>`
- `POST /api/command/broadcast`
- `POST /api/voice/command`

Swarm and geofence:
- `POST /api/swarm/mission`
- `GET /api/swarm/missions`
- `POST /api/swarm/mission/<mission_id>/abort`
- `POST /api/geofence`
- `GET /api/geofence`

Vision and intelligence:
- `POST /api/video/frame`
- `GET /api/video/latest/<node_id>`
- `GET /api/intel/risk/<node_id>`
- `GET /api/intel/predict/<node_id>`
- `POST /api/intel/insight`
- `POST /api/fire/spread`

Events and exports:
- `GET /api/stream`
- `GET /api/alerts`
- `GET /api/incidents`
- `POST /api/incidents/<incident_id>/resolve`
- `GET /api/export/csv`
- `GET /api/export/incident_report`

## Supported Robot Commands

Current valid commands in backend:

`PUMP_ON`, `PUMP_OFF`, `HALT`, `PATROL`, `FORWARD`, `BACKWARD`, `LEFT`, `RIGHT`, `NOZZLE_LEFT`, `NOZZLE_RIGHT`, `NOZZLE_CENTER`, `CALIBRATE`, `REBOOT`, `SOS`, `INVESTIGATE`, `SUPPRESS`, `RETURN_TO_BASE`, `FAST_PATROL`, `STEALTH_MODE`, `EMERGENCY`

## Run System Test Suite

With backend running:

```powershell
cd .\trinetra_markii\backend
python .\test_system.py
```

The script validates health, ingestion, node retrieval, command API, risk model, fire spread, alerts, CSV export, and swarm mission APIs.

## Database

SQLite database file:
- `trinetra_markii/backend/trinetra_markii.db`

Created/maintained automatically by backend startup (`init_db()`).

## Hardware Reference

Use `trinetra_markii/docs/hardware_config.json` as the source of truth for:
- GPIO mapping
- power and safety thresholds
- sensor/actuator settings
- network defaults
- fire detection weights and control parameters

## Notes

- This repository currently includes backend, firmware, and frontend as direct source files (no package manager for frontend).
- The backend can run with default values, but production use should set real API keys and secure `API_KEY`.
- The frontend expects the backend API to be reachable on your configured host.

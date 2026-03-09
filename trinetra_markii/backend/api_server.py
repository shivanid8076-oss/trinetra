from flask import Flask, request, jsonify, Response, send_file, stream_with_context
from flask_cors import CORS
import sqlite3, json, time, threading, os, io, csv, logging, math, hashlib, uuid
from datetime import datetime, timedelta
from functools import wraps
from collections import defaultdict, deque
import statistics

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S"
)
log = logging.getLogger("TRINETRA-MkIII")

# ── Optional imports ─────────────────────────────────────────────────────
try: from twilio.rest import Client as Twilio; TWILIO_OK = True
except: TWILIO_OK = False
try: import requests as req; REQUESTS_OK = True
except: REQUESTS_OK = False
try: import numpy as np; NUMPY_OK = True
except: NUMPY_OK = False
try:
    import smtplib
    from email.mime.text import MIMEText
    from email.mime.multipart import MIMEMultipart
    EMAIL_OK = True
except: EMAIL_OK = False
try: from openai import OpenAI; OPENAI_OK = True
except: OPENAI_OK = False

# ── Environment Config ───────────────────────────────────────────────────
try:
    from dotenv import load_dotenv; load_dotenv()
except: pass

TWILIO_SID    = os.getenv("TWILIO_SID", "")
TWILIO_AUTH   = os.getenv("TWILIO_AUTH", "")
TWILIO_FROM   = os.getenv("TWILIO_FROM", "")
ALERT_PHONE   = os.getenv("ALERT_PHONE", "")
DISCORD_WH    = os.getenv("DISCORD_WEBHOOK", "")
TELEGRAM_BOT  = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT = os.getenv("TELEGRAM_CHAT_ID", "")
EMAIL_HOST    = os.getenv("EMAIL_HOST", "smtp.gmail.com")
EMAIL_PORT    = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_USER    = os.getenv("EMAIL_USER", "")
EMAIL_PASS    = os.getenv("EMAIL_PASS", "")
ALERT_EMAIL   = os.getenv("ALERT_EMAIL", "")
API_KEY       = os.getenv("API_KEY", "markii_demo_key")
OPENAI_KEY    = os.getenv("OPENAI_API_KEY", "")
OPENWEATHER   = os.getenv("OPENWEATHER_KEY", "")

DB             = "trinetra_markii.db"
NODE_TIMEOUT   = 30
MAX_RPM        = 60
ALERT_COOLDOWN = 300
VERSION        = "MkIII-Enhanced-4.0.0"

app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": "*"}})

# ── Global State ─────────────────────────────────────────────────────────
nodes_store    = {}        # node_id → latest payload
node_commands  = {}        # node_id → pending command queue (deque)
node_rate      = {}        # node_id → [timestamps]
notified       = {}        # node_id → last alert ts
api_rate       = defaultdict(list)
lock           = threading.Lock()
weather_cache  = {}
latest_frame   = {}        # node_id → frame data
swarm_missions = {}        # mission_id → {nodes, target, status}
geo_fences     = {}        # fence_id → {lat,lon,radius,action}
sse_clients    = []        # SSE event stream clients
telemetry_buf  = deque(maxlen=500)  # rolling telemetry for SSE
incident_log   = []        # real-time incident list
voice_queue    = deque(maxlen=20)   # pending voice commands
prediction_cache = {}      # node_id → last prediction
START_TIME     = time.time()

# ── Database ─────────────────────────────────────────────────────────────
def get_db():
    c = sqlite3.connect(DB, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=NORMAL")
    return c

def init_db():
    c = get_db()
    try:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS readings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            node_id TEXT NOT NULL, timestamp TEXT NOT NULL,
            latitude REAL DEFAULT 0, longitude REAL DEFAULT 0, city TEXT DEFAULT '',
            temperature REAL DEFAULT 0, humidity REAL DEFAULT 0,
            smoke_level INTEGER DEFAULT 0, mq2_alert INTEGER DEFAULT 0,
            flame INTEGER DEFAULT 0, fire_alert INTEGER DEFAULT 0,
            fire_confidence REAL DEFAULT 0, pump_active INTEGER DEFAULT 0,
            lidar_dist_mm INTEGER DEFAULT 2000, nozzle_angle INTEGER DEFAULT 90,
            robot_state TEXT DEFAULT 'PATROL', cam_fire INTEGER DEFAULT 0,
            cam_confidence REAL DEFAULT 0, rssi INTEGER DEFAULT -100,
            uptime_s INTEGER DEFAULT 0, battery_pct REAL DEFAULT 100,
            speed_cms REAL DEFAULT 0,
            thermal_max REAL DEFAULT 0, thermal_avg REAL DEFAULT 0,
            heading_deg REAL DEFAULT 0, pitch_deg REAL DEFAULT 0, roll_deg REAL DEFAULT 0,
            battery_volt REAL DEFAULT 0, pump_current REAL DEFAULT 0,
            heap_free INTEGER DEFAULT 0, satellites INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL, node_id TEXT NOT NULL,
            alert_type TEXT NOT NULL, message TEXT NOT NULL, severity TEXT DEFAULT 'medium',
            sms_sent INTEGER DEFAULT 0, discord_sent INTEGER DEFAULT 0,
            email_sent INTEGER DEFAULT 0, telegram_sent INTEGER DEFAULT 0,
            resolved INTEGER DEFAULT 0, resolved_at TEXT
        );

        CREATE TABLE IF NOT EXISTS command_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL, node_id TEXT NOT NULL,
            command TEXT NOT NULL, source TEXT DEFAULT 'dashboard',
            executed INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS incidents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            incident_id TEXT UNIQUE NOT NULL,
            timestamp TEXT NOT NULL, node_id TEXT NOT NULL,
            type TEXT NOT NULL, severity TEXT NOT NULL,
            lat REAL DEFAULT 0, lon REAL DEFAULT 0,
            description TEXT, status TEXT DEFAULT 'ACTIVE',
            resolved_at TEXT, suppressed_by TEXT
        );

        CREATE TABLE IF NOT EXISTS swarm_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL, mission_id TEXT NOT NULL,
            event TEXT NOT NULL, nodes TEXT, details TEXT
        );

        CREATE TABLE IF NOT EXISTS audit_trail (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL, action TEXT NOT NULL,
            actor TEXT DEFAULT 'system', target TEXT, details TEXT,
            ip TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_rd_node ON readings(node_id, timestamp DESC);
        CREATE INDEX IF NOT EXISTS idx_rd_fire ON readings(fire_alert, timestamp DESC);
        CREATE INDEX IF NOT EXISTS idx_al_ts   ON alerts(timestamp DESC);
        CREATE INDEX IF NOT EXISTS idx_inc_ts  ON incidents(timestamp DESC);
        """)
        c.commit()
        log.info("✅ Database initialized (MkIII)")
    finally:
        c.close()

# ── Utilities ────────────────────────────────────────────────────────────
def sf(v, d=0.0):
    try: return float(v)
    except: return d

def si(v, d=0):
    try: return int(v)
    except: return d

def ts():
    return datetime.now().isoformat()

def require_api_key(f):
    @wraps(f)
    def dec(*a, **kw):
        k = request.headers.get("X-API-Key") or request.args.get("api_key")
        if k != API_KEY:
            audit("UNAUTHORIZED_CMD", request.remote_addr, f.__name__)
            return jsonify({"error": "Invalid API key"}), 401
        return f(*a, **kw)
    return dec

def rate_limit(max_req=100, window=60):
    def dec(f):
        @wraps(f)
        def wrapped(*a, **kw):
            ip = request.remote_addr or "unknown"
            now = time.time()
            with lock:
                api_rate[ip] = [t for t in api_rate[ip] if now - t < window]
                if len(api_rate[ip]) >= max_req:
                    return jsonify({"error": "Rate limit exceeded"}), 429
                api_rate[ip].append(now)
            return f(*a, **kw)
        return wrapped
    return dec

def audit(action, actor="system", target="", details=""):
    try:
        c = get_db()
        c.execute("INSERT INTO audit_trail (timestamp,action,actor,target,details,ip) VALUES (?,?,?,?,?,?)",
                  (ts(), action, actor, target, details, request.remote_addr if request else "system"))
        c.commit()
        c.close()
    except: pass

def normalize(data: dict) -> dict:
    node_id = str(data.get("node_id", "UNKNOWN")).strip()[:64] or "UNKNOWN"
    return {
        "node_id":         node_id,
        "temperature":     max(-20.0, min(150.0, sf(data.get("temperature"), 0))),
        "humidity":        max(0.0,   min(100.0, sf(data.get("humidity"), 0))),
        "smoke_level":     max(0,     min(4095,  si(data.get("smoke_level"), 0))),
        "mq2_alert":       bool(data.get("mq2_alert", False)),
        "flame":           bool(data.get("flame", False)),
        "fire_alert":      bool(data.get("fire_alert", False)),
        "fire_confidence": max(0.0, min(1.0, sf(data.get("fire_confidence"), 0))),
        "pump_active":     bool(data.get("pump_active", False)),
        "pump_current":    max(0.0, min(20.0, sf(data.get("pump_current"), 0))),
        "lidar_dist_mm":   max(0,   min(8000, si(data.get("lidar_dist_mm"), 2000))),
        "ultrasonic_cm":   max(0,   min(400,  si(data.get("ultrasonic_cm"), 400))),
        "nozzle_angle":    max(0,   min(180,  si(data.get("nozzle_angle"), 90))),
        "robot_state":     str(data.get("robot_state", "PATROL"))[:20],
        "cam_fire":        bool(data.get("cam_fire", False)),
        "cam_confidence":  max(0.0, min(1.0, sf(data.get("cam_confidence"), 0))),
        "thermal_max":     max(-40.0, min(200.0, sf(data.get("thermal_max"), 0))),
        "thermal_avg":     max(-40.0, min(200.0, sf(data.get("thermal_avg"), 0))),
        "heading_deg":     max(0.0, min(360.0, sf(data.get("heading_deg"), 0))),
        "pitch_deg":       max(-90.0, min(90.0, sf(data.get("pitch_deg"), 0))),
        "roll_deg":        max(-180.0, min(180.0, sf(data.get("roll_deg"), 0))),
        "latitude":        sf(data.get("latitude"), 0),
        "longitude":       sf(data.get("longitude"), 0),
        "altitude":        sf(data.get("altitude"), 0),
        "satellites":      max(0, min(20, si(data.get("satellites"), 0))),
        "speed_kmh":       max(0.0, min(50.0, sf(data.get("speed_kmh"), 0))),
        "gps_valid":       bool(data.get("gps_valid", False)),
        "city":            str(data.get("city", "?")).strip()[:80],
        "rssi":            max(-130, min(0, si(data.get("rssi"), -100))),
        "uptime_s":        si(data.get("uptime_s"), 0),
        "firmware_ver":    str(data.get("firmware_ver", "")).strip()[:40],
        "battery_volt":    max(0.0, min(15.0, sf(data.get("battery_volt"), 0))),
        "battery_pct":     max(0.0, min(100.0, sf(data.get("battery_pct"), 100))),
        "speed_cms":       max(0.0, min(200.0, sf(data.get("speed_cms"), 0))),
        "heap_free":       si(data.get("heap_free"), 0),
    }

# ── Risk Engine ───────────────────────────────────────────────────────────
def calc_risk(node_id: str) -> dict | None:
    with lock:
        if node_id not in nodes_store: return None
        n = dict(nodes_store[node_id])

    temp  = n.get("temperature", 25)
    hum   = n.get("humidity", 50)
    smoke = n.get("smoke_level", 0)
    flame = n.get("flame", False)
    conf  = n.get("fire_confidence", 0)
    cam   = n.get("cam_confidence", 0)
    lidar = n.get("lidar_dist_mm", 2000)
    state = n.get("robot_state", "PATROL")
    batt  = n.get("battery_pct", 100)

    r  = max(0, (temp - 25) * 2.5)
    r += max(0, (100 - hum) * 0.8)
    r += min(100, smoke / 30.0)
    r += 200 if flame else 0
    r += conf * 150
    r += cam  * 50
    if batt < 20: r += 20
    risk = min(100, r / 3.5)

    if   risk >= 85: level, sev = "CRITICAL", "critical"
    elif risk >= 65: level, sev = "HIGH",     "high"
    elif risk >= 40: level, sev = "MEDIUM",   "medium"
    else:            level, sev = "LOW",      "low"

    fire_prob = min(0.99, int(flame) * 0.5 + conf * 0.35 + cam * 0.15)

    return {
        "node_id":          node_id,
        "risk_score":       round(risk, 1),
        "risk_level":       level,
        "severity":         sev,
        "fire_confidence":  round(conf, 3),
        "fire_probability": round(fire_prob, 3),
        "lidar_dist_mm":    lidar,
        "robot_state":      state,
        "battery_pct":      batt,
        "recommendation":   _rec(level, state, fire_prob, batt),
    }

def _rec(level, state, fp, batt):
    if batt < 15:      return "🔋 CRITICAL: Battery depleted. RTB immediately."
    if level == "CRITICAL": return "🔥 CRITICAL: Autonomous suppression active. Requesting backup units."
    if level == "HIGH":     return "⚠️ HIGH: Robot converging. Pre-position water supply."
    if fp > 0.3:            return "🔎 ELEVATED RISK: Investigating. Standby for SUPPRESS."
    if state == "SUPPRESS": return "💧 Suppression active. Monitor reservoir level."
    return "✅ Normal patrol. All sensors nominal."

# ── Predictive Fire Spread ────────────────────────────────────────────────
def predict_spread(node_id: str) -> dict:
    with lock:
        if node_id not in nodes_store: return {}
        n = dict(nodes_store[node_id])

    temp  = n.get("temperature", 28)
    hum   = n.get("humidity", 45)
    smoke = n.get("smoke_level", 0)
    conf  = n.get("fire_confidence", 0)
    city  = n.get("city", "Delhi")

    # Wind factor from weather cache
    wind = 10
    if city in weather_cache:
        w = weather_cache[city].get("payload", {})
        wind = w.get("wind", {}).get("speed", 10) * 3.6  # m/s to km/h

    m_f   = max(0.1, 1 - (50 / 100))
    w_f   = 1 + (wind / 10) ** 1.2
    s_f   = 1.0
    rate  = 0.5 * m_f * w_f * s_f
    if temp > 35 and hum < 30: rate *= 1.8
    elif temp > 30 and hum < 40: rate *= 1.4
    rate  = max(0.5, min(15, rate))

    predictions = []
    for minutes in [5, 15, 30, 60]:
        radius = rate * minutes
        area   = math.pi * radius ** 2
        evac   = round((radius * 2 / 1000) / 4 * 60, 1)
        predictions.append({
            "minutes":   minutes,
            "radius_m":  round(radius, 1),
            "area_m2":   round(area, 1),
            "evac_min":  evac,
            "risk":      "CRITICAL" if radius > 200 else "HIGH" if radius > 100 else "MEDIUM"
        })

    result = {
        "node_id":       node_id,
        "spread_rate":   round(rate, 2),
        "wind_kmh":      round(wind, 1),
        "confidence":    round(conf, 3),
        "predictions":   predictions,
        "timestamp":     ts()
    }
    prediction_cache[node_id] = result
    return result

# ── Incident Management ───────────────────────────────────────────────────
def create_incident(node_id, itype, severity, description, lat=0, lon=0):
    inc_id = str(uuid.uuid4())[:8].upper()
    incident = {
        "incident_id": inc_id, "timestamp": ts(),
        "node_id": node_id, "type": itype, "severity": severity,
        "lat": lat, "lon": lon, "description": description,
        "status": "ACTIVE"
    }
    incident_log.append(incident)
    if len(incident_log) > 100: incident_log.pop(0)
    c = get_db()
    try:
        c.execute("INSERT INTO incidents (incident_id,timestamp,node_id,type,severity,lat,lon,description,status) VALUES (?,?,?,?,?,?,?,?,?)",
                  (inc_id, ts(), node_id, itype, severity, lat, lon, description, "ACTIVE"))
        c.commit()
    finally: c.close()
    broadcast_sse("incident", incident)
    return inc_id

# ── SSE Real-time Streaming ───────────────────────────────────────────────
def broadcast_sse(event_type: str, data: dict):
    msg = f"event: {event_type}\ndata: {json.dumps(data)}\n\n"
    with lock:
        dead = []
        for q in sse_clients:
            try: q.append(msg)
            except: dead.append(q)
        for d in dead:
            try: sse_clients.remove(d)
            except: pass

# ── Alert Channels ────────────────────────────────────────────────────────
def alert_all(node_id, atype, msg, sev="high"):
    sms  = _sms(f"🔥 TRINETRA: {msg[:140]}")
    disc = _discord(msg, atype, node_id, sev)
    eml  = _email(f"🔥 TRINETRA: {atype}", msg, node_id)
    tele = _telegram(f"🔥 *{atype}*\nNode: `{node_id}`\n{msg}")
    c = get_db()
    try:
        c.execute("INSERT INTO alerts (timestamp,node_id,alert_type,message,severity,sms_sent,discord_sent,email_sent,telegram_sent) VALUES (?,?,?,?,?,?,?,?,?)",
                  (ts(), node_id, atype, msg, sev, sms, disc, eml, tele))
        c.commit()
    finally: c.close()

def _sms(m):
    if not (TWILIO_OK and TWILIO_SID and TWILIO_AUTH): return False
    try: Twilio(TWILIO_SID, TWILIO_AUTH).messages.create(to=ALERT_PHONE, from_=TWILIO_FROM, body=m); return True
    except: return False

def _discord(msg, title, node, sev):
    if not (REQUESTS_OK and DISCORD_WH): return False
    try:
        req.post(DISCORD_WH, json={"embeds": [{"title": f"🔥 {title}", "description": msg,
            "color": 16711680 if sev == "critical" else 16753920,
            "fields": [{"name": "Node", "value": node, "inline": True},
                       {"name": "Time", "value": datetime.now().strftime("%H:%M:%S"), "inline": True}]}]}, timeout=4)
        return True
    except: return False

def _email(subj, msg, node):
    if not (EMAIL_OK and EMAIL_USER and EMAIL_PASS and ALERT_EMAIL): return False
    try:
        m = MIMEMultipart()
        m["From"] = EMAIL_USER; m["To"] = ALERT_EMAIL; m["Subject"] = subj
        m.attach(MIMEText(f"<h2>🔥 {subj}</h2><p><b>Node:</b> {node}</p><p>{msg}</p><p><b>Time:</b> {datetime.now()}</p>", "html"))
        with smtplib.SMTP(EMAIL_HOST, EMAIL_PORT) as s:
            s.starttls(); s.login(EMAIL_USER, EMAIL_PASS); s.send_message(m)
        return True
    except: return False

def _telegram(msg):
    if not (REQUESTS_OK and TELEGRAM_BOT and TELEGRAM_CHAT): return False
    try:
        req.post(f"https://api.telegram.org/bot{TELEGRAM_BOT}/sendMessage",
                 json={"chat_id": TELEGRAM_CHAT, "text": msg, "parse_mode": "Markdown"}, timeout=4)
    except: return False
    return True

# ══════════════════════════════════════════════════════════════════════════
# ── API ENDPOINTS ─────────────────────────────────────────────────────────
# ══════════════════════════════════════════════════════════════════════════

# ── Core Telemetry ────────────────────────────────────────────────────────
@app.route("/api/sensor", methods=["POST"])
@rate_limit(120, 60)
def sensor_ingest():
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "Invalid JSON"}), 400

    p   = normalize(data)
    nid = p["node_id"]
    now = time.time()

    with lock:
        node_rate.setdefault(nid, [])
        node_rate[nid] = [t for t in node_rate[nid] if now - t < 60]
        if len(node_rate[nid]) >= MAX_RPM:
            return jsonify({"status": "rate_limited"}), 429
        node_rate[nid].append(now)
        p["last_seen_ts"] = now
        nodes_store[nid]  = p

    # Persist
    c = get_db()
    try:
        # Enhanced database insert with new fields
        c.execute("""INSERT INTO readings
            (node_id,timestamp,latitude,longitude,city,temperature,humidity,
             smoke_level,mq2_alert,flame,fire_alert,fire_confidence,pump_active,
             lidar_dist_mm,nozzle_angle,robot_state,cam_fire,cam_confidence,rssi,uptime_s,battery_pct,speed_cms,
             thermal_max,thermal_avg,heading_deg,pitch_deg,roll_deg,battery_volt,pump_current,heap_free,satellites)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (nid, ts(), p["latitude"], p["longitude"], p["city"],
             p["temperature"], p["humidity"], p["smoke_level"], int(p["mq2_alert"]),
             int(p["flame"]), int(p["fire_alert"]), p["fire_confidence"],
             int(p["pump_active"]), p["lidar_dist_mm"], p["nozzle_angle"],
             p["robot_state"], int(p["cam_fire"]), p["cam_confidence"],
             p["rssi"], p["uptime_s"], p["battery_pct"], p["speed_cms"],
             p["thermal_max"], p["thermal_avg"], p["heading_deg"], p["pitch_deg"], p["roll_deg"],
             p["battery_volt"], p["pump_current"], p["heap_free"], p["satellites"]))
        c.commit()
    except sqlite3.Error as e:
        log.error(f"Database error: {e}")
    finally: c.close()

    # Fire alert with cooldown
    if p["fire_alert"]:
        last = notified.get(nid, 0)
        if now - last > ALERT_COOLDOWN:
            msg = (f"FIRE at {nid} ({p['city']}): Temp {p['temperature']}°C  "
                   f"Smoke {p['smoke_level']}  Conf {p['fire_confidence']:.0%}")
            if p.get("gps_valid"):
                msg += f" | GPS: {p['latitude']:.6f}, {p['longitude']:.6f}"
            threading.Thread(target=alert_all, args=(nid, "FIRE ALERT", msg, "critical"), daemon=True).start()
            create_incident(nid, "FIRE", "critical", msg, p["latitude"], p["longitude"])
            notified[nid] = now
    elif not p["fire_alert"] and nid in notified:
        del notified[nid]
    
    # Low battery alert
    if p["battery_pct"] < 15 and p["battery_pct"] > 0:
        last_batt_alert = notified.get(f"{nid}_battery", 0)
        if now - last_batt_alert > 600:  # 10 min cooldown
            battery_msg = f"LOW BATTERY at {nid}: {p['battery_pct']:.0f}% ({p.get('battery_volt', 0):.1f}V)"
            threading.Thread(target=alert_all, args=(nid, "LOW BATTERY", battery_msg, "high"), daemon=True).start()
            notified[f"{nid}_battery"] = now
    
    # Pump overcurrent alert
    if p.get("pump_current", 0) > 3.0:
        pump_msg = f"PUMP OVERCURRENT at {nid}: {p['pump_current']:.1f}A - Automatic shutdown triggered"
        threading.Thread(target=alert_all, args=(nid, "PUMP FAILURE", pump_msg, "high"), daemon=True).start()

    # SSE broadcast
    broadcast_sse("telemetry", {**p, "last_seen_ts": round(now)})
    telemetry_buf.append({**p, "last_seen_ts": round(now)})

    # Pending command
    resp = {"status": "ok", "timestamp": ts()}
    with lock:
        if nid in node_commands and node_commands[nid]:
            cmd = node_commands[nid].popleft()
            resp["command"] = cmd
            if not node_commands[nid]:
                del node_commands[nid]
    return jsonify(resp), 200


@app.route("/api/nodes", methods=["GET"])
def get_nodes():
    with lock:
        snapshot = {k: dict(v) for k, v in nodes_store.items()}
    now = time.time()
    result = []
    for nid, nd in snapshot.items():
        age = now - nd.get("last_seen_ts", 0)
        nd["status"]        = "OFFLINE" if age > NODE_TIMEOUT else "ONLINE"
        nd["last_seen_ago"] = round(age, 1)
        nd["risk_metrics"]  = calc_risk(nid)
        nd["prediction"]    = prediction_cache.get(nid)
        result.append(nd)
    return jsonify({"nodes": result, "count": len(result)}), 200


@app.route("/api/nodes/<node_id>", methods=["GET"])
def get_node(node_id):
    with lock:
        nd = nodes_store.get(node_id)
    if not nd:
        return jsonify({"error": "Node not found"}), 404
    age = time.time() - nd.get("last_seen_ts", 0)
    return jsonify({**nd,
        "status":       "OFFLINE" if age > NODE_TIMEOUT else "ONLINE",
        "last_seen_ago": round(age, 1),
        "risk_metrics": calc_risk(node_id),
        "prediction":   prediction_cache.get(node_id)
    }), 200


@app.route("/api/history/<node_id>", methods=["GET"])
def get_history(node_id):
    limit = min(int(request.args.get("limit", 100)), 2000)
    c = get_db()
    try:
        rows = c.execute("SELECT * FROM readings WHERE node_id=? ORDER BY timestamp DESC LIMIT ?",
                         (node_id, limit)).fetchall()
        return jsonify({"node_id": node_id, "readings": [dict(r) for r in rows], "count": len(rows)}), 200
    finally: c.close()


@app.route("/api/summary", methods=["GET"])
def get_summary():
    with lock:
        total  = len(nodes_store)
        now    = time.time()
        active = sum(1 for n in nodes_store.values() if now - n.get("last_seen_ts", 0) <= NODE_TIMEOUT)
        fires  = sum(1 for n in nodes_store.values() if n.get("fire_alert"))
        pumps  = sum(1 for n in nodes_store.values() if n.get("pump_active"))
        crits  = sum(1 for n in nodes_store.values() if (n.get("fire_confidence", 0) >= 0.85))
        avg_conf = statistics.mean([n.get("fire_confidence", 0) for n in nodes_store.values()]) if nodes_store else 0

    c = get_db()
    try:
        a24 = c.execute("SELECT COUNT(*) FROM alerts WHERE timestamp>=?",
                        ((datetime.now() - timedelta(hours=24)).isoformat(),)).fetchone()[0]
        inc_active = c.execute("SELECT COUNT(*) FROM incidents WHERE status='ACTIVE'").fetchone()[0]
    finally: c.close()

    return jsonify({
        "total_nodes": total, "active_nodes": active, "offline_nodes": total - active,
        "fire_alerts": fires, "pumps_active": pumps, "alerts_24h": a24,
        "critical_nodes": crits, "avg_confidence": round(avg_conf, 3),
        "active_incidents": inc_active,
        "timestamp": ts()
    }), 200


@app.route("/api/alerts", methods=["GET"])
def get_alerts():
    limit = min(int(request.args.get("limit", 50)), 500)
    sev   = request.args.get("severity")
    query = "SELECT * FROM alerts" + (" WHERE severity=?" if sev else "") + " ORDER BY timestamp DESC LIMIT ?"
    params = (sev, limit) if sev else (limit,)
    c = get_db()
    try:
        rows = c.execute(query, params).fetchall()
        return jsonify({"alerts": [dict(r) for r in rows], "count": len(rows)}), 200
    finally: c.close()


# ── Command System ────────────────────────────────────────────────────────
VALID_CMDS = {
    "PUMP_ON", "PUMP_OFF", "HALT", "PATROL", "FORWARD", "BACKWARD",
    "LEFT", "RIGHT", "NOZZLE_LEFT", "NOZZLE_RIGHT", "NOZZLE_CENTER",
    "CALIBRATE", "REBOOT", "SOS", "INVESTIGATE", "SUPPRESS",
    "RETURN_TO_BASE", "FAST_PATROL", "STEALTH_MODE", "EMERGENCY"
}

@app.route("/api/command/<node_id>", methods=["POST"])
@require_api_key
def send_command(node_id):
    data = request.get_json(silent=True) or {}
    cmd  = str(data.get("command", "")).upper()
    src  = data.get("source", "dashboard")
    if cmd not in VALID_CMDS:
        return jsonify({"error": f"Invalid command. Valid: {sorted(VALID_CMDS)}"}), 400
    with lock:
        if node_id not in node_commands:
            node_commands[node_id] = deque()
        node_commands[node_id].append(cmd)
    c = get_db()
    try:
        c.execute("INSERT INTO command_log (timestamp,node_id,command,source) VALUES (?,?,?,?)",
                  (ts(), node_id, cmd, src))
        c.commit()
    finally: c.close()
    audit(f"COMMAND_{cmd}", request.remote_addr, node_id)
    broadcast_sse("command", {"node_id": node_id, "command": cmd, "timestamp": ts()})
    log.info(f"📡 CMD {cmd} → {node_id}")
    return jsonify({"status": "queued", "command": cmd, "node_id": node_id}), 200


@app.route("/api/command/broadcast", methods=["POST"])
@require_api_key
def broadcast():
    data = request.get_json(silent=True) or {}
    cmd  = str(data.get("command", "")).upper()
    if cmd not in VALID_CMDS:
        return jsonify({"error": "Invalid command"}), 400
    with lock:
        ids = list(nodes_store.keys())
        for nid in ids:
            if nid not in node_commands:
                node_commands[nid] = deque()
            node_commands[nid].append(cmd)
    audit(f"BROADCAST_{cmd}", request.remote_addr, "ALL")
    broadcast_sse("broadcast", {"command": cmd, "nodes": ids, "timestamp": ts()})
    return jsonify({"status": "queued", "command": cmd, "nodes": ids}), 200


# ── Voice Command Endpoint ────────────────────────────────────────────────
@app.route("/api/voice/command", methods=["POST"])
@require_api_key
def voice_command():
    """Natural language voice commands parsed to robot instructions."""
    data = request.get_json(silent=True) or {}
    text = str(data.get("text", "")).lower().strip()
    node_id = data.get("node_id") or (list(nodes_store.keys())[0] if nodes_store else None)

    if not node_id:
        return jsonify({"error": "No node available"}), 404

    # Parse voice to command
    mapping = {
        ("pump on", "start pump", "water on", "suppress"): "PUMP_ON",
        ("pump off", "stop pump", "water off"):             "PUMP_OFF",
        ("stop", "halt", "freeze", "emergency stop"):       "HALT",
        ("patrol", "start patrol", "begin patrol"):         "PATROL",
        ("forward", "move forward", "advance"):             "FORWARD",
        ("backward", "reverse", "back up"):                 "BACKWARD",
        ("turn left", "left"):                              "LEFT",
        ("turn right", "right"):                            "RIGHT",
        ("sos", "help", "emergency"):                       "SOS",
        ("investigate", "check", "look"):                   "INVESTIGATE",
        ("calibrate", "reset sensors"):                     "CALIBRATE",
        ("return", "go home", "return to base"):            "RETURN_TO_BASE",
    }

    matched_cmd = None
    for phrases, cmd in mapping.items():
        if any(p in text for p in phrases):
            matched_cmd = cmd
            break

    if not matched_cmd:
        # Try OpenAI for complex natural language
        if OPENAI_OK and OPENAI_KEY:
            try:
                client = OpenAI(api_key=OPENAI_KEY)
                r = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": f"Convert voice command to one of: {sorted(VALID_CMDS)}. Return ONLY the command word."},
                        {"role": "user", "content": text}
                    ], max_tokens=20)
                matched_cmd = r.choices[0].message.content.strip().upper()
                if matched_cmd not in VALID_CMDS:
                    matched_cmd = None
            except: pass

    if not matched_cmd:
        return jsonify({"error": "Could not parse command", "text": text}), 422

    # Queue command
    with lock:
        if node_id not in node_commands:
            node_commands[node_id] = deque()
        node_commands[node_id].append(matched_cmd)

    voice_queue.append({"text": text, "command": matched_cmd, "node_id": node_id, "timestamp": ts()})
    return jsonify({"status": "queued", "text": text, "command": matched_cmd, "node_id": node_id}), 200


# ── Swarm Intelligence ────────────────────────────────────────────────────
@app.route("/api/swarm/mission", methods=["POST"])
@require_api_key
def create_swarm_mission():
    """Create a coordinated multi-robot mission."""
    data = request.get_json(silent=True) or {}
    mission_type  = data.get("type", "SEARCH_AND_SUPPRESS")
    target_lat    = sf(data.get("target_lat", 0))
    target_lon    = sf(data.get("target_lon", 0))
    nodes_req     = data.get("nodes", [])

    with lock:
        available = [nid for nid, n in nodes_store.items()
                     if time.time() - n.get("last_seen_ts", 0) <= NODE_TIMEOUT]

    nodes_assigned = nodes_req if nodes_req else available[:3]
    if not nodes_assigned:
        return jsonify({"error": "No nodes available"}), 400

    mission_id = str(uuid.uuid4())[:8].upper()
    mission = {
        "mission_id":    mission_id,
        "type":          mission_type,
        "target_lat":    target_lat,
        "target_lon":    target_lon,
        "nodes":         nodes_assigned,
        "status":        "ACTIVE",
        "created_at":    ts(),
        "assignments":   {}
    }

    # Assign roles based on mission type
    roles = ["LEAD", "SUPPORT", "COVERAGE", "RESERVE"]
    for i, nid in enumerate(nodes_assigned):
        role = roles[i] if i < len(roles) else "SUPPORT"
        mission["assignments"][nid] = role
        cmd = "SUPPRESS" if mission_type == "SEARCH_AND_SUPPRESS" else "INVESTIGATE"
        with lock:
            if nid not in node_commands: node_commands[nid] = deque()
            node_commands[nid].append(cmd)

    swarm_missions[mission_id] = mission
    broadcast_sse("swarm_mission", mission)
    audit("SWARM_MISSION", request.remote_addr, mission_id, json.dumps({"nodes": nodes_assigned}))
    return jsonify(mission), 200


@app.route("/api/swarm/missions", methods=["GET"])
def get_swarm_missions():
    return jsonify({"missions": list(swarm_missions.values()), "count": len(swarm_missions)}), 200


@app.route("/api/swarm/mission/<mission_id>/abort", methods=["POST"])
@require_api_key
def abort_mission(mission_id):
    if mission_id not in swarm_missions:
        return jsonify({"error": "Mission not found"}), 404
    swarm_missions[mission_id]["status"] = "ABORTED"
    for nid in swarm_missions[mission_id].get("nodes", []):
        with lock:
            if nid not in node_commands: node_commands[nid] = deque()
            node_commands[nid].append("HALT")
    broadcast_sse("swarm_abort", {"mission_id": mission_id})
    return jsonify({"status": "aborted", "mission_id": mission_id}), 200


# ── Geo-fencing ───────────────────────────────────────────────────────────
@app.route("/api/geofence", methods=["POST"])
@require_api_key
def create_geofence():
    data = request.get_json(silent=True) or {}
    fid  = data.get("fence_id") or str(uuid.uuid4())[:8].upper()
    geo_fences[fid] = {
        "fence_id":   fid,
        "name":       data.get("name", f"Zone {fid}"),
        "lat":        sf(data.get("lat", 0)),
        "lon":        sf(data.get("lon", 0)),
        "radius_m":   sf(data.get("radius_m", 100)),
        "action":     data.get("action", "ALERT"),  # ALERT | PATROL | SUPPRESS
        "active":     True,
        "created_at": ts()
    }
    return jsonify(geo_fences[fid]), 200


@app.route("/api/geofence", methods=["GET"])
def get_geofences():
    return jsonify({"fences": list(geo_fences.values())}), 200


# ── Camera & YOLO ─────────────────────────────────────────────────────────
@app.route("/api/video/frame", methods=["POST"])
def video_frame():
    data = request.get_json(silent=True) or {}
    node_id    = data.get("node_id", "MARKII-01")
    frame_b64  = data.get("frame", "")
    confidence = float(data.get("confidence", 0.4))

    detections    = []
    fire_detected = False
    fire_conf     = 0.0

    try:
        import base64
        from PIL import Image
        import io as _io
        from ultralytics import YOLO

        img_data = base64.b64decode(frame_b64.split(",")[-1])
        img = Image.open(_io.BytesIO(img_data)).convert("RGB")
        img_np = __import__('numpy').array(img)

        # Load model once (lazy init)
        if not hasattr(video_frame, "_model"):
            model_paths = ["yolo11n.pt", "yolov8n.pt", "yolov10n.pt", "best.pt"]
            for mpath in model_paths:
                if os.path.exists(mpath):
                    try:
                        video_frame._model = YOLO(mpath)
                        log.info(f"✅ YOLO loaded: {mpath}")
                        break
                    except Exception as me:
                        log.warning(f"Failed loading {mpath}: {me}")
            if not hasattr(video_frame, "_model"):
                try:
                    log.info("Auto-downloading yolo11n.pt...")
                    video_frame._model = YOLO("yolo11n.pt")
                    log.info("✅ YOLO downloaded and loaded")
                except Exception as de:
                    log.error(f"YOLO download failed: {de}")

        if hasattr(video_frame, "_model"):
            results = video_frame._model(img_np, conf=confidence, verbose=False)
            for r in results:
                for box in r.boxes:
                    cls  = r.names[int(box.cls[0])]
                    conf_val = float(box.conf[0])
                    x1, y1, x2, y2 = [int(v) for v in box.xyxy[0]]
                    detections.append({"class": cls, "confidence": conf_val, "bbox": [x1, y1, x2, y2]})
                    if any(w in cls.lower() for w in ["fire", "smoke", "flame", "burning"]):
                        fire_detected = True
                        fire_conf = max(fire_conf, conf_val)
    except Exception as e:
        log.debug(f"YOLO inference error: {e}")

    with lock:
        latest_frame[node_id] = {
            "frame":       frame_b64, "detections": detections,
            "fire":        fire_detected, "confidence": fire_conf,
            "timestamp":   ts(), "node_id": node_id
        }

    return jsonify({
        "detections": detections, "fire": fire_detected,
        "fire_confidence": fire_conf, "count": len(detections)
    }), 200


@app.route("/api/video/latest/<node_id>", methods=["GET"])
def video_latest(node_id):
    with lock:
        frame = dict(latest_frame.get(node_id, {}))
    if not frame:
        return jsonify({"error": "No frame available"}), 404
    return jsonify(frame), 200


# ── Predictive Intelligence ───────────────────────────────────────────────
@app.route("/api/intel/risk/all", methods=["GET"])
def risk_all():
    with lock: ids = list(nodes_store.keys())
    risks = [r for nid in ids if (r := calc_risk(nid))]
    risks.sort(key=lambda x: x["risk_score"], reverse=True)
    return jsonify({"risks": risks, "count": len(risks)}), 200


@app.route("/api/intel/risk/<node_id>", methods=["GET"])
def risk_node(node_id):
    r = calc_risk(node_id)
    if not r: return jsonify({"error": "Node not found"}), 404
    return jsonify(r), 200


@app.route("/api/intel/predict/<node_id>", methods=["GET"])
def predict_node(node_id):
    result = predict_spread(node_id)
    if not result: return jsonify({"error": "Node not found"}), 404
    return jsonify(result), 200


@app.route("/api/intel/predict/all", methods=["GET"])
def predict_all():
    with lock: ids = list(nodes_store.keys())
    results = [r for nid in ids if (r := predict_spread(nid))]
    return jsonify({"predictions": results, "count": len(results)}), 200


@app.route("/api/intel/insight", methods=["POST"])
def insight():
    with lock:
        nodes = list(nodes_store.values())[:5]

    fire_nodes  = [n for n in nodes if n.get("fire_alert")]
    smoke_nodes = [n for n in nodes if n.get("smoke_level", 0) > 1200]
    pump_nodes  = [n for n in nodes if n.get("pump_active")]

    if OPENAI_OK and OPENAI_KEY:
        try:
            client = OpenAI(api_key=OPENAI_KEY)
            ctx    = json.dumps(nodes, indent=2)
            r      = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a wildfire incident commander AI. Provide concise tactical advice in 4 bullet points. Be specific with numbers."},
                    {"role": "user",   "content": f"Robot sensor data:\n{ctx}\nGive tactical recommendations."}
                ], max_tokens=400)
            return jsonify({"insight": r.choices[0].message.content, "source": "openai"}), 200
        except Exception as e:
            log.warning(f"OpenAI: {e}")

    # Deterministic fallback
    lines = ["📊 TRINETRA AEGIS Mark III — Tactical Situation Report\n"]
    lines.append(f"• Active robots: {len(nodes)} | Fire alerts: {len(fire_nodes)} | Pumps: {len(pump_nodes)}")
    if fire_nodes:
        lines.append(f"• 🔥 FIRE CONFIRMED at: {[n['node_id'] for n in fire_nodes]}")
        lines.append(f"   → Max confidence: {max(n.get('fire_confidence',0) for n in fire_nodes):.0%}")
        lines.append(f"   → Temperature peak: {max(n.get('temperature',0) for n in fire_nodes):.1f}°C")
        lines.append("• RECOMMENDATION: Activate all suppression units. Alert local fire brigade.")
    elif smoke_nodes:
        lines.append(f"• ⚠️ Elevated smoke at: {[n['node_id'] for n in smoke_nodes]}")
        lines.append("• RECOMMENDATION: Dispatch nearest robot to investigate.")
    else:
        lines.append("• ✅ All zones clear — nominal patrol in progress.")
        lines.append("• RECOMMENDATION: Continue scheduled patrol rotation.")
    return jsonify({"insight": "\n".join(lines), "source": "heuristic"}), 200


# ── Incidents ─────────────────────────────────────────────────────────────
@app.route("/api/incidents", methods=["GET"])
def get_incidents():
    limit  = min(int(request.args.get("limit", 50)), 500)
    status = request.args.get("status")
    c = get_db()
    try:
        q = "SELECT * FROM incidents" + (" WHERE status=?" if status else "") + " ORDER BY timestamp DESC LIMIT ?"
        p = (status, limit) if status else (limit,)
        rows = c.execute(q, p).fetchall()
        return jsonify({"incidents": [dict(r) for r in rows], "count": len(rows)}), 200
    finally: c.close()


@app.route("/api/incidents/<incident_id>/resolve", methods=["POST"])
@require_api_key
def resolve_incident(incident_id):
    c = get_db()
    try:
        c.execute("UPDATE incidents SET status='RESOLVED', resolved_at=? WHERE incident_id=?",
                  (ts(), incident_id))
        c.commit()
        for inc in incident_log:
            if inc.get("incident_id") == incident_id:
                inc["status"] = "RESOLVED"
        broadcast_sse("incident_resolved", {"incident_id": incident_id, "timestamp": ts()})
        return jsonify({"status": "resolved", "incident_id": incident_id}), 200
    finally: c.close()


# ── SSE Real-time Stream ──────────────────────────────────────────────────
@app.route("/api/stream", methods=["GET"])
def sse_stream():
    """Server-Sent Events endpoint for real-time dashboard updates."""
    client_queue = deque(maxlen=100)
    with lock:
        sse_clients.append(client_queue)

    def generate():
        yield "retry: 3000\n\n"
        yield f"event: connected\ndata: {json.dumps({'status': 'connected', 'timestamp': ts()})}\n\n"
        while True:
            try:
                if client_queue:
                    yield client_queue.popleft()
                else:
                    # Heartbeat
                    yield f"event: heartbeat\ndata: {json.dumps({'ts': round(time.time())})}\n\n"
                    time.sleep(2)
            except GeneratorExit:
                break
        with lock:
            try: sse_clients.remove(client_queue)
            except: pass

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive"
        }
    )


# ── Weather & Spread ──────────────────────────────────────────────────────
@app.route("/api/weather/<city>", methods=["GET"])
def weather(city="Delhi"):
    if not OPENWEATHER: return jsonify({"error": "No API key"}), 503
    now = time.time()
    c   = weather_cache.get(city)
    if c and now - c["ts"] < 300:
        return jsonify(c["payload"]), 200
    try:
        r = req.get(f"http://api.openweathermap.org/data/2.5/weather?q={city}&appid={OPENWEATHER}&units=metric", timeout=5)
        r.raise_for_status()
        weather_cache[city] = {"ts": now, "payload": r.json()}
        return jsonify(r.json()), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 503


@app.route("/api/fire/spread", methods=["POST"])
def fire_spread():
    d     = request.get_json(silent=True) or {}
    temp  = sf(d.get("temperature", 30))
    hum   = sf(d.get("humidity", 40))
    wind  = sf(d.get("wind_kmh", 10))
    slope = sf(d.get("slope_deg", 0))
    fuel  = sf(d.get("fuel_moisture", 12))

    m_f  = max(0.1, 1 - fuel / 30)
    w_f  = 1 + (wind / 10) ** 1.2
    s_f  = 1 + (slope / 45) * 0.5
    rate = 0.5 * m_f * w_f * s_f
    if temp > 35 and hum < 30: rate *= 1.8
    elif temp > 30 and hum < 40: rate *= 1.4
    rate = max(0.5, min(15, rate))

    predictions = []
    for mins in [5, 15, 30, 60]:
        r = rate * mins
        predictions.append({
            "minutes": mins, "radius_m": round(r, 1),
            "area_m2": round(math.pi * r**2, 0),
            "evacuation_time_min": round((r * 2 / 1000) / 4 * 60, 1)
        })

    return jsonify({
        "spread_rate_m_per_min": round(rate, 2),
        "spread_radius_30min_m": round(rate * 30, 2),
        "evacuation_time_min":   round((rate * 30 * 2 / 1000) / 4 * 60, 1),
        "predictions":           predictions,
        "inputs":                {"temperature": temp, "humidity": hum, "wind_kmh": wind}
    }), 200


# ── Audit Trail ───────────────────────────────────────────────────────────
@app.route("/api/audit", methods=["GET"])
@require_api_key
def get_audit():
    limit = min(int(request.args.get("limit", 100)), 1000)
    c = get_db()
    try:
        rows = c.execute("SELECT * FROM audit_trail ORDER BY timestamp DESC LIMIT ?", (limit,)).fetchall()
        return jsonify({"audit": [dict(r) for r in rows], "count": len(rows)}), 200
    finally: c.close()


# ── Data Export ───────────────────────────────────────────────────────────
@app.route("/api/export/csv", methods=["GET"])
def export_csv():
    c = get_db()
    try:
        cur  = c.execute("SELECT * FROM readings ORDER BY timestamp DESC LIMIT 10000")
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
    finally: c.close()
    out = io.StringIO()
    w   = csv.writer(out)
    w.writerow(cols)
    for r in rows: w.writerow(list(r))
    out.seek(0)
    return Response(out.getvalue(), mimetype="text/csv",
        headers={"Content-Disposition": "attachment;filename=trinetra_mkiii_export.csv"})


@app.route("/api/export/incident_report", methods=["GET"])
def export_incident_report():
    """Generate a JSON incident report for the hackathon demo."""
    with lock:
        nodes_snap = {k: dict(v) for k, v in nodes_store.items()}

    c = get_db()
    try:
        incidents = [dict(r) for r in c.execute("SELECT * FROM incidents ORDER BY timestamp DESC LIMIT 20").fetchall()]
        alerts    = [dict(r) for r in c.execute("SELECT * FROM alerts ORDER BY timestamp DESC LIMIT 20").fetchall()]
        commands  = [dict(r) for r in c.execute("SELECT * FROM command_log ORDER BY timestamp DESC LIMIT 20").fetchall()]
    finally: c.close()

    report = {
        "report_id":       str(uuid.uuid4())[:8].upper(),
        "generated_at":    ts(),
        "system_version":  VERSION,
        "summary": {
            "total_nodes":    len(nodes_snap),
            "active_nodes":   sum(1 for n in nodes_snap.values() if time.time() - n.get("last_seen_ts",0) <= NODE_TIMEOUT),
            "total_incidents": len(incidents),
            "total_alerts":   len(alerts),
            "total_commands": len(commands),
            "swarm_missions": len(swarm_missions)
        },
        "nodes":     list(nodes_snap.values()),
        "incidents": incidents,
        "alerts":    alerts,
        "commands":  commands,
        "missions":  list(swarm_missions.values())
    }
    return jsonify(report), 200


# ── Health & Diagnostics ──────────────────────────────────────────────────
@app.route("/api/health", methods=["GET"])
def health():
    with lock:
        total  = len(nodes_store)
        now    = time.time()
        active = sum(1 for n in nodes_store.values() if now - n.get("last_seen_ts", 0) <= NODE_TIMEOUT)

    c = get_db()
    try: db_ok = True; c.close()
    except: db_ok = False

    return jsonify({
        "status":     "healthy",
        "version":    VERSION,
        "timestamp":  ts(),
        "uptime_s":   int(time.time() - START_TIME),
        "nodes":      {"total": total, "active": active},
        "database":   db_ok,
        "sse_clients": len(sse_clients),
        "active_missions": sum(1 for m in swarm_missions.values() if m.get("status") == "ACTIVE"),
        "capabilities": {
            "yolo": True, "openai": bool(OPENAI_KEY), "twilio": TWILIO_OK and bool(TWILIO_SID),
            "discord": bool(DISCORD_WH), "telegram": bool(TELEGRAM_BOT)
        }
    }), 200


@app.route("/")
def index():
    if os.path.exists("web_app.html"):
        return send_file("web_app.html")
    return f"<h1>TRINETRA AEGIS {VERSION}</h1>", 200


# ── Background Watchdog ───────────────────────────────────────────────────
def watchdog():
    offline_alerted = {}
    while True:
        time.sleep(10)
        now = time.time()
        with lock:
            snap = {k: dict(v) for k, v in nodes_store.items()}
        for nid, nd in snap.items():
            age = now - nd.get("last_seen_ts", 0)
            if age > NODE_TIMEOUT:
                with lock:
                    if nid in nodes_store: nodes_store[nid]["status"] = "OFFLINE"
                if now - offline_alerted.get(nid, 0) > 600:
                    threading.Thread(target=alert_all,
                        args=(nid, "NODE OFFLINE", f"Robot {nid} offline ({age:.0f}s)", "medium"), daemon=True).start()
                    offline_alerted[nid] = now
                    broadcast_sse("node_offline", {"node_id": nid, "age": round(age)})
            else:
                offline_alerted.pop(nid, None)
        # Periodic spread prediction for all active nodes
        with lock:
            active_ids = [k for k, v in nodes_store.items() if now - v.get("last_seen_ts",0) <= NODE_TIMEOUT]
        for nid in active_ids:
            predict_spread(nid)


# ── Main ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    init_db()
    threading.Thread(target=watchdog, daemon=True).start()

    log.info("=" * 65)
    log.info(f"🚀 TRINETRA AEGIS {VERSION} — IIT Kanpur Edition")
    log.info("=" * 65)
    log.info("📡  http://0.0.0.0:5000")
    log.info("🌐  Open web_app.html in browser")
    log.info(f"🔑  API Key: {API_KEY}")
    log.info("📡  SSE Stream: /api/stream")
    log.info("🤖  Swarm API: /api/swarm/mission")
    log.info("=" * 65)

    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)
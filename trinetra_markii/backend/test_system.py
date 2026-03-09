#!/usr/bin/env python3
"""
═══════════════════════════════════════════════════════════════════════
TRINETRA AEGIS Mark III — System Validation & Testing Suite
Comprehensive automated tests for all hardware and software components
═══════════════════════════════════════════════════════════════════════
"""

import sys
import time
import requests
import json
from datetime import datetime
from colorama import init, Fore, Style

init(autoreset=True)

# Configuration
API_SERVER = "http://localhost:5000"
API_KEY = "markii_demo_key"
NODE_ID = "AEGIS-01"

class TestSuite:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.warnings = 0
        self.tests = []
        
    def test(self, name, func):
        """Run a test and track results"""
        print(f"\n{Fore.CYAN}[TEST] {name}{Style.RESET_ALL}")
        try:
            result = func()
            if result:
                print(f"{Fore.GREEN}✅ PASSED{Style.RESET_ALL}")
                self.passed += 1
                self.tests.append({"name": name, "status": "PASS"})
                return True
            else:
                print(f"{Fore.RED}❌ FAILED{Style.RESET_ALL}")
                self.failed += 1
                self.tests.append({"name": name, "status": "FAIL"})
                return False
        except Exception as e:
            print(f"{Fore.RED}❌ ERROR: {e}{Style.RESET_ALL}")
            self.failed += 1
            self.tests.append({"name": name, "status": "ERROR", "error": str(e)})
            return False
    
    def warn(self, message):
        """Print warning"""
        print(f"{Fore.YELLOW}⚠️  WARNING: {message}{Style.RESET_ALL}")
        self.warnings += 1
    
    def print_summary(self):
        """Print test summary"""
        print("\n" + "═" * 70)
        print(f"{Fore.CYAN}TEST SUMMARY{Style.RESET_ALL}")
        print("═" * 70)
        total = self.passed + self.failed
        success_rate = (self.passed / total * 100) if total > 0 else 0
        
        print(f"Total Tests:  {total}")
        print(f"{Fore.GREEN}Passed:       {self.passed}{Style.RESET_ALL}")
        print(f"{Fore.RED}Failed:       {self.failed}{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}Warnings:     {self.warnings}{Style.RESET_ALL}")
        print(f"\nSuccess Rate: {success_rate:.1f}%")
        
        if self.failed == 0:
            print(f"\n{Fore.GREEN}🎉 ALL TESTS PASSED!{Style.RESET_ALL}")
        else:
            print(f"\n{Fore.RED}⚠️  SOME TESTS FAILED - Review logs above{Style.RESET_ALL}")
        
        print("═" * 70 + "\n")

# Test Suite Instance
suite = TestSuite()

# ═══════════════════════════════════════════════════════════════════════
#  API SERVER TESTS
# ═══════════════════════════════════════════════════════════════════════

def test_server_running():
    """Check if API server is reachable"""
    try:
        r = requests.get(f"{API_SERVER}/api/health", timeout=5)
        return r.status_code == 200
    except:
        print(f"   Server not reachable at {API_SERVER}")
        return False

def test_health_endpoint():
    """Validate health endpoint response"""
    r = requests.get(f"{API_SERVER}/api/health", timeout=5)
    if r.status_code != 200:
        return False
    data = r.json()
    required_fields = ["status", "version", "timestamp", "uptime_s"]
    for field in required_fields:
        if field not in data:
            print(f"   Missing field: {field}")
            return False
    print(f"   Version: {data.get('version')}")
    print(f"   Uptime: {data.get('uptime_s')}s")
    return True

def test_telemetry_ingestion():
    """Test sensor data ingestion"""
    payload = {
        "node_id": NODE_ID,
        "temperature": 28.5,
        "humidity": 45.2,
        "smoke_level": 350,
        "flame": False,
        "fire_confidence": 0.12,
        "latitude": 28.6139,
        "longitude": 77.2090,
        "battery_pct": 85.0
    }
    r = requests.post(f"{API_SERVER}/api/sensor", json=payload, timeout=5)
    if r.status_code != 200:
        print(f"   HTTP {r.status_code}: {r.text}")
        return False
    result = r.json()
    print(f"   Status: {result.get('status')}")
    return result.get('status') == 'ok'

def test_node_retrieval():
    """Test node data retrieval"""
    r = requests.get(f"{API_SERVER}/api/nodes/{NODE_ID}", timeout=5)
    if r.status_code != 200:
        return False
    data = r.json()
    if data.get('node_id') != NODE_ID:
        print(f"   Node ID mismatch")
        return False
    print(f"   State: {data.get('robot_state')}")
    print(f"   Fire Confidence: {data.get('fire_confidence', 0):.1%}")
    return True

def test_command_api():
    """Test command sending (with API key)"""
    payload = {"command": "HALT"}
    headers = {"X-API-Key": API_KEY}
    r = requests.post(f"{API_SERVER}/api/command/{NODE_ID}", 
                      json=payload, headers=headers, timeout=5)
    if r.status_code != 200:
        print(f"   HTTP {r.status_code}")
        return False
    result = r.json()
    print(f"   Command queued: {result.get('command')}")
    return result.get('status') == 'queued'

def test_summary_endpoint():
    """Test summary statistics"""
    r = requests.get(f"{API_SERVER}/api/summary", timeout=5)
    if r.status_code != 200:
        return False
    data = r.json()
    print(f"   Total Nodes: {data.get('total_nodes')}")
    print(f"   Active Nodes: {data.get('active_nodes')}")
    print(f"   Fire Alerts: {data.get('fire_alerts')}")
    return 'total_nodes' in data

def test_risk_analysis():
    """Test risk calculation"""
    r = requests.get(f"{API_SERVER}/api/intel/risk/{NODE_ID}", timeout=5)
    if r.status_code != 200:
        return False
    data = r.json()
    if 'risk_score' not in data:
        return False
    print(f"   Risk Score: {data.get('risk_score')}")
    print(f"   Risk Level: {data.get('risk_level')}")
    return True

def test_fire_spread_prediction():
    """Test fire spread model"""
    payload = {"temperature": 35, "humidity": 30, "wind_kmh": 15}
    r = requests.post(f"{API_SERVER}/api/fire/spread", json=payload, timeout=5)
    if r.status_code != 200:
        return False
    data = r.json()
    if 'spread_rate_m_per_min' not in data:
        return False
    print(f"   Spread Rate: {data.get('spread_rate_m_per_min')} m/min")
    return True

def test_alerts_retrieval():
    """Test alerts history"""
    r = requests.get(f"{API_SERVER}/api/alerts?limit=10", timeout=5)
    if r.status_code != 200:
        return False
    data = r.json()
    print(f"   Alert Count: {data.get('count')}")
    return 'alerts' in data

def test_export_csv():
    """Test CSV export"""
    r = requests.get(f"{API_SERVER}/api/export/csv", timeout=5)
    if r.status_code != 200:
        return False
    content_type = r.headers.get('Content-Type', '')
    if 'csv' not in content_type.lower():
        print(f"   Wrong content type: {content_type}")
        return False
    print(f"   CSV Size: {len(r.content)} bytes")
    return True

def test_swarm_mission():
    """Test swarm mission creation"""
    payload = {
        "type": "SEARCH_AND_SUPPRESS",
        "target_lat": 28.6139,
        "target_lon": 77.2090,
        "nodes": [NODE_ID]
    }
    headers = {"X-API-Key": API_KEY}
    r = requests.post(f"{API_SERVER}/api/swarm/mission", 
                      json=payload, headers=headers, timeout=5)
    if r.status_code != 200:
        return False
    data = r.json()
    print(f"   Mission ID: {data.get('mission_id')}")
    return 'mission_id' in data

# ═══════════════════════════════════════════════════════════════════════
#  HARDWARE VALIDATION TESTS (requires robot connection)
# ═══════════════════════════════════════════════════════════════════════

def test_hardware_sensors():
    """Check if all sensor data is present"""
    r = requests.get(f"{API_SERVER}/api/nodes/{NODE_ID}", timeout=5)
    if r.status_code != 200:
        return False
    data = r.json()
    
    required = ['temperature', 'humidity', 'smoke_level', 'lidar_dist_mm', 
                'rssi', 'battery_pct', 'uptime_s']
    missing = [f for f in required if f not in data or data[f] is None]
    
    if missing:
        print(f"   Missing sensor data: {missing}")
        suite.warn("Some sensors may not be connected")
    
    # Check for realistic values
    if data.get('temperature', 0) < -20 or data.get('temperature', 0) > 80:
        suite.warn("Temperature value out of expected range")
    
    if data.get('battery_pct', 100) < 10:
        suite.warn("Battery critically low!")
    
    print(f"   Temperature: {data.get('temperature', 'N/A')}°C")
    print(f"   Humidity: {data.get('humidity', 'N/A')}%")
    print(f"   Smoke Level: {data.get('smoke_level', 'N/A')}")
    print(f"   LIDAR: {data.get('lidar_dist_mm', 'N/A')}mm")
    print(f"   Battery: {data.get('battery_pct', 'N/A')}%")
    
    return len(missing) == 0

def test_gps_data():
    """Check GPS functionality"""
    r = requests.get(f"{API_SERVER}/api/nodes/{NODE_ID}", timeout=5)
    if r.status_code != 200:
        return False
    data = r.json()
    
    if not data.get('gps_valid'):
        suite.warn("GPS not locked - ensure module has clear sky view")
        return True  # Not a failure, just a warning
    
    lat = data.get('latitude', 0)
    lon = data.get('longitude', 0)
    sats = data.get('satellites', 0)
    
    print(f"   GPS: {lat:.6f}, {lon:.6f}")
    print(f"   Satellites: {sats}")
    
    if sats < 4:
        suite.warn("Low satellite count - GPS accuracy may be reduced")
    
    return True

def test_imu_data():
    """Check IMU orientation data"""
    r = requests.get(f"{API_SERVER}/api/nodes/{NODE_ID}", timeout=5)
    if r.status_code != 200:
        return False
    data = r.json()
    
    heading = data.get('heading_deg', 0)
    pitch = data.get('pitch_deg', 0)
    roll = data.get('roll_deg', 0)
    
    print(f"   Heading: {heading:.1f}°")
    print(f"   Pitch: {pitch:.1f}°")
    print(f"   Roll: {roll:.1f}°")
    
    # Sanity check
    if abs(pitch) > 45 or abs(roll) > 45:
        suite.warn("Robot may be tilted - place on level surface")
    
    return True

def test_thermal_camera():
    """Check thermal camera if available"""
    r = requests.get(f"{API_SERVER}/api/nodes/{NODE_ID}", timeout=5)
    if r.status_code != 200:
        return False
    data = r.json()
    
    thermal_max = data.get('thermal_max', 0)
    thermal_avg = data.get('thermal_avg', 0)
    
    if thermal_max == 0 and thermal_avg == 0:
        suite.warn("Thermal camera not connected or not enabled")
        return True  # Not a failure
    
    print(f"   Thermal Max: {thermal_max:.1f}°C")
    print(f"   Thermal Avg: {thermal_avg:.1f}°C")
    
    if thermal_max > 60:
        suite.warn("Hot spot detected!")
    
    return True

# ═══════════════════════════════════════════════════════════════════════
#  MAIN TEST EXECUTION
# ═══════════════════════════════════════════════════════════════════════

def run_all_tests():
    """Execute all tests"""
    print("\n" + "═" * 70)
    print(f"{Fore.CYAN}TRINETRA AEGIS Mark III — System Validation Suite{Style.RESET_ALL}")
    print("═" * 70)
    print(f"API Server: {API_SERVER}")
    print(f"Node ID:    {NODE_ID}")
    print(f"Time:       {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("═" * 70)
    
    # API Server Tests
    print(f"\n{Fore.YELLOW}═══ API SERVER TESTS ═══{Style.RESET_ALL}")
    suite.test("Server Reachability", test_server_running)
    suite.test("Health Endpoint", test_health_endpoint)
    suite.test("Telemetry Ingestion", test_telemetry_ingestion)
    suite.test("Node Retrieval", test_node_retrieval)
    suite.test("Command API", test_command_api)
    suite.test("Summary Statistics", test_summary_endpoint)
    suite.test("Risk Analysis", test_risk_analysis)
    suite.test("Fire Spread Prediction", test_fire_spread_prediction)
    suite.test("Alerts History", test_alerts_retrieval)
    suite.test("CSV Export", test_export_csv)
    suite.test("Swarm Mission", test_swarm_mission)
    
    # Hardware Tests
    print(f"\n{Fore.YELLOW}═══ HARDWARE VALIDATION ═══{Style.RESET_ALL}")
    suite.test("Sensor Data", test_hardware_sensors)
    suite.test("GPS Module", test_gps_data)
    suite.test("IMU Module", test_imu_data)
    suite.test("Thermal Camera", test_thermal_camera)
    
    # Print summary
    suite.print_summary()
    
    # Generate report
    report = {
        "timestamp": datetime.now().isoformat(),
        "api_server": API_SERVER,
        "node_id": NODE_ID,
        "total_tests": suite.passed + suite.failed,
        "passed": suite.passed,
        "failed": suite.failed,
        "warnings": suite.warnings,
        "success_rate": (suite.passed / (suite.passed + suite.failed) * 100) if (suite.passed + suite.failed) > 0 else 0,
        "tests": suite.tests
    }
    
    # Save report
    with open("test_report.json", "w") as f:
        json.dump(report, f, indent=2)
    
    print(f"📄 Detailed report saved to: test_report.json\n")
    
    # Exit code
    sys.exit(0 if suite.failed == 0 else 1)

if __name__ == "__main__":
    try:
        run_all_tests()
    except KeyboardInterrupt:
        print(f"\n\n{Fore.YELLOW}⚠️  Tests interrupted by user{Style.RESET_ALL}")
        sys.exit(1)
    except Exception as e:
        print(f"\n\n{Fore.RED}❌ FATAL ERROR: {e}{Style.RESET_ALL}")
        sys.exit(1)

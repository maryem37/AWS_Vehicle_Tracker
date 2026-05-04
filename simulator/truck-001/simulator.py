"""
FleetPro — GPS Simulator: truck-001
=====================================
Route:     Sfax → Tunis-Carthage Airport
Protocol:  MQTT over TLS (port 8883)
Trigger:   Run manually in AWS CloudShell

How it works:
  1. Fetches a real driving route from the free OSRM routing API
     (falls back to straight-line interpolation if OSRM is unreachable)
  2. Publishes each GPS waypoint to the IoT Core topic 'fleet/location'
     every 4 seconds, using X.509 certificate authentication
  3. IoT Core rule FleetIoTRule forwards each message to Lambda
     FleetLocationSave → DynamoDB + WebSocket broadcast → live map update

Requirements (pre-installed in CloudShell):
  pip install paho-mqtt

Certificate files expected at:
  ~/fleet-certs/AmazonRootCA1.pem
  ~/fleet-certs/certificate.pem.crt
  ~/fleet-certs/private.pem.key

Run:
  python3 simulator/truck-001/simulator.py
"""

import paho.mqtt.client as mqtt
import json
import time
import ssl
import urllib.request

# ── IoT Core configuration ─────────────────────────────────────────────────────
ENDPOINT  = "ale9jqnpy68e6-ats.iot.us-east-1.amazonaws.com"
TOPIC     = "fleet/location"
CERT_PATH = "/home/cloudshell-user/fleet-certs/"      # certificates live here

# ── Truck identity & route ─────────────────────────────────────────────────────
TRUCK_ID  = "truck-001"
SPEED_KMH = 90          # reported speed while en route
INTERVAL  = 4           # seconds between GPS publishes

# Departure: Sfax city centre
START_LNG, START_LAT = 10.7600, 34.7400

# Destination: Tunis-Carthage International Airport
END_LNG,   END_LAT   = 10.2272, 36.8510


def get_route(slng, slat, elng, elat):
    """
    Fetch a real driving route from the OSRM public API.
    Returns a list of (lat, lng) tuples following actual roads (A1 highway).
    Falls back to straight-line interpolation if the request fails.
    """
    url = (
        f"http://router.project-osrm.org/route/v1/driving/"
        f"{slng},{slat};{elng},{elat}"
        f"?overview=full&geometries=geojson&steps=true"
    )
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            data = json.loads(r.read())
        coords = data['routes'][0]['geometry']['coordinates']
        # OSRM returns [lng, lat] — swap to (lat, lng)
        return [(round(c[1], 6), round(c[0], 6)) for c in coords]
    except Exception as e:
        print(f"[WARN] OSRM failed ({e}), using straight-line fallback")
        steps = 100
        return [
            (
                slat + (elat - slat) * i / steps,
                slng + (elng - slng) * i / steps
            )
            for i in range(steps + 1)
        ]


# ── Fetch route ────────────────────────────────────────────────────────────────
print(f"[{TRUCK_ID}] Fetching real road route: Sfax → Tunis Airport…")
route = get_route(START_LNG, START_LAT, END_LNG, END_LAT)
print(f"[{TRUCK_ID}] Route loaded: {len(route)} GPS waypoints")

# ── MQTT client with TLS ───────────────────────────────────────────────────────
client = mqtt.Client(client_id=TRUCK_ID)
client.tls_set(
    ca_certs  = CERT_PATH + "AmazonRootCA1.pem",      # AWS root CA
    certfile  = CERT_PATH + "certificate.pem.crt",    # thing certificate
    keyfile   = CERT_PATH + "private.pem.key",        # private key
    tls_version = ssl.PROTOCOL_TLSv1_2
)
client.connect(ENDPOINT, 8883)
client.loop_start()   # non-blocking network loop

print(f"[{TRUCK_ID}] Connected — following real A1 highway! 🚛\n")

# ── Main publish loop ──────────────────────────────────────────────────────────
for i, (lat, lng) in enumerate(route):
    payload = {
        "deviceId":  TRUCK_ID,
        "latitude":  lat,
        "longitude": lng,
        "speed":     SPEED_KMH if i < len(route) - 1 else 0,
        "timestamp": int(time.time())
    }
    client.publish(TOPIC, json.dumps(payload))
    print(f"  [{i+1:>3}/{len(route)}] lat={lat}, lng={lng}")
    time.sleep(INTERVAL)

print(f"\n✅ [{TRUCK_ID}] ARRIVED at Tunis Airport!\n")

# ── Keep publishing arrival position so the map stays updated ─────────────────
while True:
    client.publish(TOPIC, json.dumps({
        "deviceId":  TRUCK_ID,
        "latitude":  END_LAT,
        "longitude": END_LNG,
        "speed":     0,
        "timestamp": int(time.time())
    }))
    time.sleep(10)

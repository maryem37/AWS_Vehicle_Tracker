# 🚛 FleetPro GPS Simulators

Each simulator connects to AWS IoT Core via **MQTT over TLS** (port 8883),
fetches a real driving route from the OSRM routing API, and publishes GPS
waypoints every 4 seconds to the `fleet/location` topic.

---

## Folder Structure

```
simulator/
├── truck-001/
│   └── simulator.py       # Sfax → Tunis Airport  (speed: 90 km/h)
├── truck-002/
│   └── simulator.py       # Sousse → Tunis Airport (speed: 75 km/h)
├── truck-003/
│   └── simulator.py       # Bizerte → Tunis Airport (speed: 85 km/h)
└── README.md
```

---

## Certificate Setup

Each truck authenticates with its own X.509 certificate issued by AWS IoT Core.

### Expected file layout in CloudShell

```
~/fleet-certs/
├── AmazonRootCA1.pem          ← shared root CA (truck-001 uses this directly)
├── certificate.pem.crt        ← truck-001 certificate
├── private.pem.key            ← truck-001 private key
├── truck-002/
│   ├── AmazonRootCA1.pem
│   ├── certificate.pem.crt
│   └── private.pem.key
└── truck-003/
    ├── AmazonRootCA1.pem
    ├── certificate.pem.crt
    └── private.pem.key
```

### How to create a new IoT Thing + certificate

```bash
# 1. Create the Thing
aws iot create-thing --thing-name truck-001 --region us-east-1

# 2. Create and download certificates
aws iot create-keys-and-certificate \
  --set-as-active \
  --certificate-pem-outfile ~/fleet-certs/certificate.pem.crt \
  --public-key-outfile      ~/fleet-certs/public.pem.key \
  --private-key-outfile     ~/fleet-certs/private.pem.key \
  --region us-east-1

# Note the certificateArn from the output ↑

# 3. Download the root CA
curl -o ~/fleet-certs/AmazonRootCA1.pem \
  https://www.amazontrust.com/repository/AmazonRootCA1.pem

# 4. Create and attach a policy that allows IoT publish
aws iot create-policy \
  --policy-name FleetTruckPolicy \
  --policy-document '{
    "Version":"2012-10-17",
    "Statement":[{
      "Effect":"Allow",
      "Action":["iot:Connect","iot:Publish"],
      "Resource":"*"
    }]
  }' \
  --region us-east-1

# 5. Attach policy to certificate  (replace CERT_ARN)
aws iot attach-policy \
  --policy-name FleetTruckPolicy \
  --target CERT_ARN \
  --region us-east-1

# 6. Attach certificate to Thing  (replace CERT_ARN and THING_NAME)
aws iot attach-thing-principal \
  --thing-name truck-001 \
  --principal CERT_ARN \
  --region us-east-1
```

---

## Running the Simulators

### Install dependency (once in CloudShell)

```bash
pip install paho-mqtt
```

### Run all 3 trucks in parallel

```bash
# Open 3 CloudShell tabs, or use background processes:
python3 simulator/truck-001/simulator.py &
python3 simulator/truck-002/simulator.py &
python3 simulator/truck-003/simulator.py &
wait
```

### Expected output

```
[truck-001] Fetching real road route: Sfax → Tunis Airport…
[truck-001] Route loaded: 147 GPS waypoints
[truck-001] Connected — following real A1 highway! 🚛

  [  1/147] lat=34.7401, lng=10.7598
  [  2/147] lat=34.7523, lng=10.7441
  ...
  [147/147] lat=36.8510, lng=10.2272

✅ [truck-001] ARRIVED at Tunis Airport!
```

---

## MQTT Payload Format

```json
{
  "deviceId":  "truck-001",
  "latitude":  36.1234,
  "longitude": 10.5678,
  "speed":     90,
  "timestamp": 1714341190
}
```

This matches the IoT Rule SQL: `SELECT * FROM 'fleet/location'`  
→ forwarded to Lambda `FleetLocationSave` → DynamoDB + WebSocket broadcast.

---

## Route Source

Routes are fetched from the **OSRM Project** public routing API:
`http://router.project-osrm.org` — free, no API key required.

If OSRM is unavailable, each simulator falls back to a straight-line
interpolation between the departure city and the airport.

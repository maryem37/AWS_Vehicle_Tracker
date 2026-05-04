# 🚛 FleetPro — Real-Time Fleet Tracking on AWS

A serverless, real-time truck tracking dashboard built with **6 AWS services**.  
Trucks publish GPS coordinates via IoT Core → the map updates live in every browser tab via WebSocket → clients receive an email the moment their shipment arrives.

---

## 📸 Architecture Overview

```
GPS Simulator (CloudShell / Python)
         │
         │  MQTT  publish("fleet/location", { deviceId, lat, lng, timestamp })
         ▼
┌─────────────────────┐
│   AWS IoT Core      │  Rule: SELECT * FROM 'fleet/location'
│   FleetIoTRule      │
└────────┬────────────┘
         │  invoke (sync)
         ▼
┌─────────────────────────┐        ┌──────────────────────┐
│  Lambda                 │  save  │  DynamoDB            │
│  FleetLocationSave      │───────▶│  FleetPositions      │
│                         │        │  (deviceId, lat, lng,│
└────────┬────────────────┘        │   timestamp)         │
         │  invoke async           └──────────────────────┘
         ▼
┌─────────────────────────┐        ┌──────────────────────┐
│  Lambda                 │ scan   │  DynamoDB            │
│  FleetLocationSendTo    │───────▶│  WebSocketConnections│
│  Client                 │        │  (ConnectionId)      │
│                         │        └──────────────────────┘
│  • Arrival detection    │  post_to_connection ──▶ Browser (WebSocket)
│  • SNS alert on arrival │
└────────┬────────────────┘
         │  publish (on arrival)
         ▼
┌─────────────────────┐
│  SNS                │  email ──▶ Client inbox
│  fleet-alerts topic │
└─────────────────────┘

Browser ──── WebSocket ────▶ API Gateway (FleetWebSocketAPI)
                              │  $connect     → FleetSaveWebsocketConnectionId
                              │  $disconnect  → FleetWebsocketConnectionDelete

Browser ──── POST /register ▶ API Gateway (HTTP)
                              └─▶ Lambda: FleetRegisterVehicle → SNS subscribe
```

---

## 🗂️ Repository Structure

```
fleetpro/
│
├── frontend/
│   └── index.html                        # Full single-page app (hosted on S3)
│
├── lambda/
│   ├── FleetLocationSave/
│   │   └── lambda_function.py            # IoT → DynamoDB + async invoke
│   │
│   ├── FleetLocationSendToClient/
│   │   └── lambda_function.py            # WebSocket broadcast + SNS arrival alert
│   │
│   ├── FleetSaveWebsocketConnectionId/
│   │   └── lambda_function.py            # WebSocket $connect handler
│   │
│   ├── FleetWebsocketConnectionDelete/
│   │   └── lambda_function.py            # WebSocket $disconnect handler
│   │
│   └── FleetRegisterVehicle/
│       └── register_vehicle.py           # REST POST /register — SNS subscribe
│
├── iot/
│   └── FleetIoTRule.md                   # IoT Core rule docs + CLI commands
│
├── simulator/
│   └── simulator.py                      # Python GPS simulator (CloudShell)
│
└── README.md
```

---

## ☁️ AWS Services Used

| Service | Role in FleetPro |
|---|---|
| **S3** | Hosts the static frontend (`index.html`) as a public website |
| **IoT Core** | Receives MQTT GPS messages from simulators via rule `FleetIoTRule` |
| **Lambda** | 5 functions handle the full data pipeline (see table below) |
| **DynamoDB** | Two tables: truck positions + active WebSocket connections |
| **API Gateway** | WebSocket API for live map updates + HTTP API for vehicle registration |
| **SNS** | Emails clients a confirmation link on registration, then an arrival alert |

### Lambda Functions

| Function | Trigger | Action |
|---|---|---|
| `FleetLocationSave` | IoT Core rule | Save GPS to DynamoDB → invoke broadcast |
| `FleetLocationSendToClient` | Async invoke | Detect arrival → SNS alert → WebSocket broadcast |
| `FleetSaveWebsocketConnectionId` | WS `$connect` | Store ConnectionId in DynamoDB |
| `FleetWebsocketConnectionDelete` | WS `$disconnect` | Remove ConnectionId from DynamoDB |
| `FleetRegisterVehicle` | HTTP POST | Subscribe client email to SNS topic |

### DynamoDB Tables

| Table | Partition Key | Purpose |
|---|---|---|
| `FleetPositions` | `deviceId` (String) | Stores latest GPS position per truck |
| `WebSocketConnections` | `ConnectionId` (String) | Tracks active browser WebSocket sessions |

---

## 🚀 Setup Guide

### Prerequisites

- AWS account with access to: IoT Core, Lambda, DynamoDB, API Gateway, SNS, S3
- AWS CLI configured (`aws configure`)
- Python 3.9+ (for simulator)

---

### Step 1 — DynamoDB Tables

```bash
# Positions table
aws dynamodb create-table \
  --table-name FleetPositions \
  --attribute-definitions AttributeName=deviceId,AttributeType=S \
  --key-schema AttributeName=deviceId,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST \
  --region us-east-1

# WebSocket connections table
aws dynamodb create-table \
  --table-name WebSocketConnections \
  --attribute-definitions AttributeName=ConnectionId,AttributeType=S \
  --key-schema AttributeName=ConnectionId,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST \
  --region us-east-1
```

---

### Step 2 — SNS Topic

```bash
aws sns create-topic --name fleet-alerts --region us-east-1
# Note the TopicArn in the output — you'll need it for Lambda env vars
```

---

### Step 3 — Deploy Lambda Functions

For each function, zip and deploy:

```bash
# Example for FleetLocationSave
cd lambda/FleetLocationSave
zip function.zip lambda_function.py

aws lambda create-function \
  --function-name FleetLocationSave \
  --runtime python3.12 \
  --handler lambda_function.lambda_handler \
  --role arn:aws:iam::YOUR_ACCOUNT_ID:role/YOUR_LAMBDA_ROLE \
  --zip-file fileb://function.zip \
  --region us-east-1
```

Repeat for all 5 Lambda functions. Set these **environment variables** on `FleetLocationSendToClient`:

| Variable | Value |
|---|---|
| `CONNECTIONS_TABLE` | `WebSocketConnections` |
| `SNS_TOPIC_ARN` | `arn:aws:sns:us-east-1:YOUR_ACCOUNT_ID:fleet-alerts` |
| `WEBSOCKET_ENDPOINT` | `https://YOUR_WS_API_ID.execute-api.us-east-1.amazonaws.com/production` |

And on `FleetRegisterVehicle`:

| Variable | Value |
|---|---|
| `SNS_TOPIC_ARN` | `arn:aws:sns:us-east-1:YOUR_ACCOUNT_ID:fleet-alerts` |

---

### Step 4 — API Gateway WebSocket API

1. Create a WebSocket API named `FleetWebSocketAPI`
2. Add routes:
   - `$connect`    → `FleetSaveWebsocketConnectionId`
   - `$disconnect` → `FleetWebsocketConnectionDelete`
3. Deploy to stage `production`
4. Note the WSS endpoint: `wss://YOUR_ID.execute-api.us-east-1.amazonaws.com/production`

---

### Step 5 — API Gateway HTTP API (Vehicle Registration)

1. Create an HTTP API
2. Add route: `POST /register` → `FleetRegisterVehicle`
3. Deploy to stage `prod`
4. Note the endpoint: `https://YOUR_ID.execute-api.us-east-1.amazonaws.com/prod/register`

---

### Step 6 — IoT Core Rule

```bash
aws iot create-topic-rule \
  --rule-name FleetIoTRule \
  --topic-rule-payload '{
    "sql": "SELECT * FROM '"'"'fleet/location'"'"'",
    "awsIotSqlVersion": "2016-03-23",
    "ruleDisabled": false,
    "actions": [{"lambda": {"functionArn": "arn:aws:lambda:us-east-1:YOUR_ACCOUNT_ID:function:FleetLocationSave"}}]
  }' \
  --region us-east-1

# Allow IoT to invoke Lambda
aws lambda add-permission \
  --function-name FleetLocationSave \
  --statement-id iot-invoke \
  --action lambda:InvokeFunction \
  --principal iot.amazonaws.com \
  --source-arn arn:aws:iot:us-east-1:YOUR_ACCOUNT_ID:rule/FleetIoTRule \
  --region us-east-1
```

---

### Step 7 — S3 Static Website

```bash
# Create bucket
aws s3api create-bucket --bucket fleet-tracker-YOUR_NAME --region us-east-1

# Enable static website hosting
aws s3 website s3://fleet-tracker-YOUR_NAME/ \
  --index-document index.html

# Update WS_URL and LAMBDA_URL in index.html, then upload
aws s3 cp frontend/index.html s3://fleet-tracker-YOUR_NAME/ \
  --content-type text/html --acl public-read
```

---

### Step 8 — Run Simulators

```bash
# From CloudShell — run 3 trucks in parallel
python3 simulator/simulator.py --truck truck-001 --from sfax &
python3 simulator/simulator.py --truck truck-002 --from sousse &
python3 simulator/simulator.py --truck truck-003 --from bizerte &
wait
```

Open your S3 website URL in a browser — trucks appear on the map immediately.

---

## 📧 Client Email Notification Flow

```
Dispatcher fills "Add Vehicle" form with client email
           │
           ▼
FleetRegisterVehicle → sns.subscribe(email)
           │
           ▼
AWS sends "Confirm subscription" email to client
Client clicks the link once
           │
           ▼
Truck arrives within 2 km of Tunis Airport
           │
           ▼
FleetLocationSendToClient → sns.publish()
           │
           ▼
Client receives:  "🚛 TRUCK-001 Arrived at Tunis Airport"
```

---

## 🔧 Key Design Decisions

**Why async Lambda invocation (InvocationType='Event')?**  
IoT Core → FleetLocationSave is synchronous and fast (just a DynamoDB write). The WebSocket broadcast can take longer (it loops over all connections), so it runs in a separate async Lambda to avoid blocking IoT.

**Why scan() for WebSocket connections?**  
The connections table is small (typically < 20 rows). A full scan is simpler than maintaining a GSI. For production scale, consider a GSI on a status attribute.

**Why in-memory `arrived_cache` in Lambda?**  
Lambda containers are reused, so the cache prevents duplicate SNS alerts within one container's lifetime. For multi-container scenarios (high traffic), move this to a DynamoDB conditional write.

---

## 👩‍💻 Author

Built by **Mariem Kbaier** as a cloud architecture project on AWS.

---

## 🐛 Bug Fixes & Improvements (v1.1)

### FleetLocationSave
- **Bug fixed:** `speed` field from simulator payload was silently dropped — it was never saved to DynamoDB and never forwarded to the broadcast Lambda. Fix: `speed` is now persisted as a Number (`N`) in `FleetPositions` and included in the async invoke payload to `FleetLocationSendToClient`.
- **Bug fixed:** `timestamp` was stored as a String (`S`) even though simulators publish it as an integer epoch. Fix: stored as Number (`N`) so DynamoDB can sort/filter by time.

### FleetLocationSendToClient
- **Bug fixed:** `GoneException` detection used `str(type(e))` which is unreliable across SDK versions. Fix: replaced with a proper `ClientError` check (`exc.response['Error']['Code'] == 'GoneException'`) with a string fallback for older SDK versions.
- **Improvement:** `speed` field is now read from the incoming payload and forwarded to all WebSocket clients, so the frontend can display live km/h without computing it solely client-side.

### FleetRegisterVehicle
- **Bug fixed (critical):** The HTTP method check for CORS pre-flight used `event['requestContext']['http']['method']` — the format for **HTTP API v2**. `FleetRegisterAPI` is a **REST API (v1)**, which puts the method at `event['requestContext']['httpMethod']`. This meant all `OPTIONS` pre-flight requests returned a 500, causing CORS failures in some browsers. Fix: `get_http_method()` now reads from both locations, trying REST API format first.

### DynamoDB — FleetPositions table
The `timestamp` attribute should be updated to type `Number (N)` to match the integer epoch seconds the simulators publish. If you created the table with `timestamp` as a String, no migration is needed — DynamoDB is schemaless; the fix applies to new writes automatically.

### WebSocket API — $default route
The `$default` route currently has no integration. Add a Lambda integration pointing to `FleetLocationSendToClient` so that any message sent from the browser (e.g. a ping or reconnect payload) is handled gracefully instead of timing out.

### SNS — Pending subscription
The subscription for `YOUR_REAL_EMAIL@gmail.com` is still `Confirmation en attente`. Check that inbox (including spam) and click the confirmation link so arrival alerts are delivered.

---

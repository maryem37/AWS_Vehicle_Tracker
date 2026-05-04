"""
FleetLocationSave — Lambda Function
=====================================
Triggered by: AWS IoT Core Rule (FleetIoTRule)
Topic:        fleet/location
Purpose:
  1. Save the truck's GPS position (including speed) to DynamoDB (FleetPositions table)
  2. Asynchronously invoke FleetLocationSendToClient to broadcast
     the position to all connected WebSocket clients in real time

DynamoDB Table: FleetPositions
  - Partition key: deviceId (String)
  - Other fields: latitude, longitude, speed, timestamp (epoch seconds as Number)
"""

import json
import boto3

# DynamoDB client (low-level) for put_item
dynamodb = boto3.client('dynamodb')

# Lambda client to invoke the broadcast function
lambda_client = boto3.client('lambda')


def lambda_handler(event, context):
    """
    Entry point called by IoT Core whenever a message is published
    to the MQTT topic 'fleet/location'.

    Expected event payload (from IoT Rule SQL: SELECT * FROM 'fleet/location'):
    {
        "deviceId":  "truck-001",
        "latitude":  36.1234,
        "longitude": 10.5678,
        "speed":     90,          (km/h — optional, defaults to 0)
        "timestamp": 1714329190   (epoch seconds)
    }
    """
    try:
        device_id = event['deviceId']
        latitude  = event['latitude']
        longitude = event['longitude']
        speed     = event.get('speed', 0)          # km/h — optional, defaults 0
        timestamp = event.get('timestamp', 0)

        # ── Step 1: Persist position in DynamoDB ──────────────────────────
        # timestamp stored as Number (N) so DynamoDB can sort/filter by it.
        dynamodb.put_item(
            TableName='FleetPositions',
            Item={
                'deviceId':  {'S': device_id},
                'latitude':  {'N': str(latitude)},
                'longitude': {'N': str(longitude)},
                'speed':     {'N': str(speed)},
                'timestamp': {'N': str(int(timestamp))}
            }
        )
        print(f"[OK] Position saved — {device_id} @ ({latitude}, {longitude}) {speed}km/h")

        # ── Step 2: Async broadcast to WebSocket clients ───────────────────
        # InvocationType='Event' means fire-and-forget (no wait for response).
        # This keeps IoT→Lambda latency low. Speed is forwarded so the
        # frontend can display live km/h without computing it client-side.
        lambda_client.invoke(
            FunctionName='FleetLocationSendToClient',
            InvocationType='Event',          # non-blocking async call
            Payload=json.dumps({
                'deviceId':  device_id,
                'latitude':  latitude,
                'longitude': longitude,
                'speed':     speed
            })
        )

        return {'statusCode': 200, 'body': 'OK'}

    except Exception as e:
        print(f"[ERROR] FleetLocationSave: {e}")
        return {'statusCode': 500, 'body': str(e)}

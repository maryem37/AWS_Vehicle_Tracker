"""
FleetLocationSave — Lambda Function
=====================================
Triggered by: AWS IoT Core Rule (FleetIoTRule)
Topic:        fleet/location
Purpose:
  1. Save the truck's GPS position to DynamoDB (FleetPositions table)
  2. Asynchronously invoke FleetLocationSendToClient to broadcast
     the position to all connected WebSocket clients in real time

DynamoDB Table: FleetPositions
  - Partition key: deviceId (String)
  - Other fields: latitude, longitude, timestamp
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
        "timestamp": "2026-04-28T21:13:10Z"   (or epoch ms)
    }
    """
    try:
        device_id = event['deviceId']
        latitude  = event['latitude']
        longitude = event['longitude']
        timestamp = str(event['timestamp'])

        # ── Step 1: Persist position in DynamoDB ──────────────────────────
        dynamodb.put_item(
            TableName='FleetPositions',
            Item={
                'deviceId':  {'S': device_id},
                'latitude':  {'N': str(latitude)},
                'longitude': {'N': str(longitude)},
                'timestamp': {'S': timestamp}
            }
        )
        print(f"[OK] Position saved — {device_id} @ ({latitude}, {longitude})")

        # ── Step 2: Async broadcast to WebSocket clients ───────────────────
        # InvocationType='Event' means fire-and-forget (no wait for response).
        # This keeps IoT→Lambda latency low.
        lambda_client.invoke(
            FunctionName='FleetLocationSendToClient',
            InvocationType='Event',          # non-blocking async call
            Payload=json.dumps({
                'deviceId':  device_id,
                'latitude':  latitude,
                'longitude': longitude
            })
        )

        return {'statusCode': 200, 'body': 'OK'}

    except Exception as e:
        print(f"[ERROR] FleetLocationSave: {e}")
        return {'statusCode': 500, 'body': str(e)}

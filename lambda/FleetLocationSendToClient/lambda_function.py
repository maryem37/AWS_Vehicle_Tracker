"""
FleetLocationSendToClient — Lambda Function
============================================
Triggered by: FleetLocationSave (async invoke) OR IoT Core directly
Purpose:
  1. Detect if a truck has arrived at Tunis-Carthage Airport (within 2 km)
  2. If arrived → publish an SNS email alert to subscribed clients
  3. Broadcast the GPS payload (including speed) to ALL active WebSocket
     connections stored in the WebSocketConnections DynamoDB table

DynamoDB Table: WebSocketConnections
  - Partition key: ConnectionId (String)
  - Stale connections are cleaned up automatically on GoneException

SNS Topic: fleet-alerts
  - Client emails are subscribed via FleetRegisterVehicle
  - SNS sends "confirm subscription" email first, then arrival alerts

Environment variables (set in Lambda console):
  CONNECTIONS_TABLE   — default: WebSocketConnections
  SNS_TOPIC_ARN       — default: arn:aws:sns:us-east-1:215901015799:fleet-alerts
  WEBSOCKET_ENDPOINT  — default: https://5y4i66857g.execute-api.us-east-1.amazonaws.com/production
"""

import json
import boto3
import os
import math
from botocore.exceptions import ClientError

# ── AWS clients ────────────────────────────────────────────────────────────────
dynamodb = boto3.resource('dynamodb', region_name='us-east-1')
sns      = boto3.client('sns',        region_name='us-east-1')

# ── Environment variables (set in Lambda console) ─────────────────────────────
table_name = os.environ.get('CONNECTIONS_TABLE', 'WebSocketConnections')
SNS_TOPIC  = os.environ.get('SNS_TOPIC_ARN',
             'arn:aws:sns:us-east-1:215901015799:fleet-alerts')

# ── Destination: Tunis-Carthage International Airport ────────────────────────
AIRPORT = {'lat': 36.8510, 'lng': 10.2272}

# In-memory set to avoid sending duplicate arrival alerts within one Lambda
# container lifetime (resets on cold start — acceptable for this use case).
# For multi-container deployments at scale, move this to a DynamoDB
# conditional write to guarantee exactly-once delivery.
arrived_cache = set()


# ── Helpers ───────────────────────────────────────────────────────────────────

def haversine(lat1, lng1, lat2, lng2):
    """Return the great-circle distance in kilometres between two coordinates."""
    R    = 6371                         # Earth radius in km
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a    = (math.sin(dlat / 2) ** 2
            + math.cos(math.radians(lat1))
            * math.cos(math.radians(lat2))
            * math.sin(dlng / 2) ** 2)
    return R * 2 * math.asin(math.sqrt(a))


def is_gone_exception(exc):
    """
    Detect a stale WebSocket connection.
    Works for both the raw ClientError code and the high-level exception name,
    covering all SDK versions.
    """
    if isinstance(exc, ClientError):
        return exc.response['Error']['Code'] == 'GoneException'
    return 'GoneException' in type(exc).__name__


# ── Handler ───────────────────────────────────────────────────────────────────

def lambda_handler(event, context):
    """
    Expected payload (from FleetLocationSave async invoke):
    {
        "deviceId":  "truck-001",
        "latitude":  36.8490,
        "longitude": 10.2260,
        "speed":     90           (km/h — forwarded to all WebSocket clients)
    }
    Also handles API Gateway envelope  { "body": "{...}" }  if invoked directly.
    """
    # Support API Gateway envelope  { "body": "{...}" }
    data = (json.loads(event['body'])
            if isinstance(event.get('body'), str)
            else event)

    # WebSocket Management API endpoint
    endpoint   = os.environ.get(
        'WEBSOCKET_ENDPOINT',
        'https://5y4i66857g.execute-api.us-east-1.amazonaws.com/production'
    )
    apigateway = boto3.client('apigatewaymanagementapi', endpoint_url=endpoint)
    table      = dynamodb.Table(table_name)

    # ── 1. Arrival detection ──────────────────────────────────────────────────
    try:
        lat       = float(data.get('latitude',  0))
        lng       = float(data.get('longitude', 0))
        device_id = data.get('deviceId', 'unknown')
        speed     = data.get('speed', 0)            # km/h — passed through to clients
        dist      = haversine(lat, lng, AIRPORT['lat'], AIRPORT['lng'])

        if dist < 2.0 and device_id not in arrived_cache:
            # Mark as arrived so we don't send duplicate alerts per container
            arrived_cache.add(device_id)
            print(f"[ARRIVAL] {device_id} — {dist:.2f} km from airport")

            # Publish to SNS → triggers email to all confirmed subscribers
            sns.publish(
                TopicArn=SNS_TOPIC,
                Subject=f'🚛 {device_id.upper()} Arrived at Tunis Airport',
                Message=(
                    f'FleetPro Alert\n\n'
                    f'Vehicle {device_id.upper()} has arrived at '
                    f'Tunis-Carthage International Airport.\n\n'
                    f'Distance to airport: {dist:.2f} km\n'
                    f'Coordinates: {lat:.4f}, {lng:.4f}\n\n'
                    f'Thank you for using FleetPro.'
                )
            )
            print(f"[SNS] Alert sent for {device_id}")

    except Exception as e:
        # Non-fatal: log and continue to broadcast step
        print(f"[ERROR] Arrival detection: {e}")

    # ── 2. WebSocket broadcast ────────────────────────────────────────────────
    try:
        connections = table.scan().get('Items', [])
        print(f"[WS] Broadcasting to {len(connections)} connection(s)")

        for conn in connections:
            conn_id = conn['ConnectionId']
            try:
                apigateway.post_to_connection(
                    ConnectionId=conn_id,
                    Data=json.dumps(data)   # forward the full GPS payload (incl. speed)
                )
            except Exception as e:
                if is_gone_exception(e):
                    # Client disconnected without a clean close — purge stale entry
                    print(f"[WS] Stale connection removed: {conn_id}")
                    table.delete_item(Key={'ConnectionId': conn_id})
                else:
                    print(f"[WS] Send error ({conn_id}): {e}")

    except Exception as e:
        print(f"[ERROR] WebSocket broadcast: {e}")

    return {'statusCode': 200, 'body': 'OK'}

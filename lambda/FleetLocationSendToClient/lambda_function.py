"""
FleetLocationSendToClient — Lambda Function
============================================
Triggered by: FleetLocationSave (async invoke) OR IoT Core directly
Purpose:
  1. Detect if a truck has arrived at Tunis-Carthage Airport (within 2 km)
  2. If arrived → publish an SNS email alert to subscribed clients
  3. Broadcast the GPS payload to ALL active WebSocket connections
     stored in the WebSocketConnections DynamoDB table

DynamoDB Table: WebSocketConnections
  - Partition key: ConnectionId (String)
  - Stale connections (GoneException) are cleaned up automatically

SNS Topic: fleet-alerts
  - Client emails are subscribed via FleetRegisterVehicle
  - SNS sends "confirm subscription" email first, then arrival alerts
"""

import json
import boto3
import os
import math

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
# container lifetime (resets on cold start — acceptable for this use case)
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


# ── Handler ───────────────────────────────────────────────────────────────────

def lambda_handler(event, context):
    """
    Expected payload (from FleetLocationSave or IoT Core):
    {
        "deviceId":  "truck-001",
        "latitude":  36.8490,
        "longitude": 10.2260
    }
    API Gateway wraps the body as a JSON string — handle both formats.
    """
    # Support API Gateway envelope  { "body": "{...}" }
    data = (json.loads(event['body'])
            if isinstance(event.get('body'), str)
            else event)

    # WebSocket Management API endpoint
    endpoint    = os.environ.get(
        'WEBSOCKET_ENDPOINT',
        'https://5y4i66857g.execute-api.us-east-1.amazonaws.com/production'
    )
    apigateway  = boto3.client('apigatewaymanagementapi', endpoint_url=endpoint)
    table       = dynamodb.Table(table_name)

    # ── 1. Arrival detection ──────────────────────────────────────────────────
    try:
        lat       = float(data.get('latitude',  0))
        lng       = float(data.get('longitude', 0))
        device_id = data.get('deviceId', 'unknown')
        dist      = haversine(lat, lng, AIRPORT['lat'], AIRPORT['lng'])

        if dist < 2.0 and device_id not in arrived_cache:
            # Mark as arrived so we don't send duplicate alerts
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
                    Data=json.dumps(data)   # forward the original GPS payload
                )
            except Exception as e:
                if 'GoneException' in str(type(e)):
                    # Client disconnected without a proper close — clean up
                    print(f"[WS] Stale connection removed: {conn_id}")
                    table.delete_item(Key={'ConnectionId': conn_id})
                else:
                    print(f"[WS] Send error ({conn_id}): {e}")

    except Exception as e:
        print(f"[ERROR] WebSocket broadcast: {e}")

    return {'statusCode': 200, 'body': 'OK'}

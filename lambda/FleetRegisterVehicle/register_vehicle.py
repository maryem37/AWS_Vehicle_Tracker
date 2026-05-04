"""
FleetRegisterVehicle — Lambda Function
========================================
Triggered by: REST API Gateway (FleetRegisterAPI)
Endpoint:     POST /prod/register
Purpose:
  Called by the FleetPro web UI when a dispatcher registers a new truck.
  If a client email is provided, the function subscribes that email to
  the SNS topic 'fleet-alerts'.

  SNS email subscription flow:
    1. This function calls sns.subscribe() → AWS sends a
       "Confirm subscription" email to the client.
    2. Client clicks the confirmation link once.
    3. When the truck arrives, FleetLocationSendToClient calls
       sns.publish() → confirmed subscribers receive the arrival alert.

SNS Topic: fleet-alerts (arn:aws:sns:us-east-1:215901015799:fleet-alerts)

CORS headers are included so the browser can call this endpoint directly.

NOTE: FleetRegisterAPI is a REST API (not HTTP API v2).
  REST API events carry the HTTP method at:
    event['requestContext']['httpMethod']   ← REST API (used here)
  HTTP API v2 events carry it at:
    event['requestContext']['http']['method']
  This function handles both formats for resilience.
"""

import json
import boto3
import os
import re

sns       = boto3.client('sns', region_name='us-east-1')
SNS_TOPIC = os.environ.get(
    'SNS_TOPIC_ARN',
    'arn:aws:sns:us-east-1:215901015799:fleet-alerts'
)

# CORS headers — allow calls from any origin (S3 static site, localhost, etc.)
CORS_HEADERS = {
    'Access-Control-Allow-Origin':  '*',
    'Access-Control-Allow-Headers': 'Content-Type',
    'Access-Control-Allow-Methods': 'POST,OPTIONS'
}


def extract_email(raw: str) -> str:
    """
    Sanitise the email field from the frontend form.
    Handles accidental markdown links like [email](mailto:user@example.com)
    as well as plain email addresses.
    """
    # Markdown mailto link
    match = re.search(r'mailto:([^\)]+)', raw)
    if match:
        return match.group(1).strip()
    # Plain email pattern
    match = re.search(r'[\w\.-]+@[\w\.-]+\.\w+', raw)
    if match:
        return match.group(0).strip()
    return raw.strip()


def get_http_method(event: dict) -> str:
    """
    Return the HTTP method regardless of whether this is a REST API (v1)
    or HTTP API (v2) event.

    REST API  → event['requestContext']['httpMethod']
    HTTP API  → event['requestContext']['http']['method']
    Direct    → event['httpMethod']  (test invocations)
    """
    ctx = event.get('requestContext', {})
    return (
        ctx.get('httpMethod')                   # REST API v1  ← FleetRegisterAPI
        or ctx.get('http', {}).get('method')    # HTTP API v2  (fallback)
        or event.get('httpMethod', '')           # direct test invocation
    )


def lambda_handler(event, context):
    """
    Expected request body (JSON):
    {
        "action":        "register_vehicle",
        "vehicleId":     "truck-004",
        "plate":         "123 TU 456",
        "driver":        "Ahmed Ben Ali",
        "departureCity": "Sfax",
        "cargo":         "Electronics",
        "priority":      "normal",
        "clientName":    "Acme Corp",
        "clientEmail":   "client@example.com"   ← optional
    }

    Response:
    {
        "success":   true,
        "emailSent": true,
        "email":     "client@example.com",
        "message":   "Vehicle truck-004 registered. Email sent to client@example.com"
    }
    """
    # ── CORS pre-flight (browser OPTIONS request) ─────────────────────────────
    if get_http_method(event) == 'OPTIONS':
        return {'statusCode': 200, 'headers': CORS_HEADERS, 'body': ''}

    try:
        # Parse body — API Gateway sends it as a JSON string
        body = (json.loads(event.get('body', '{}'))
                if isinstance(event.get('body'), str)
                else event)

        raw_email  = body.get('clientEmail', '').strip()
        email      = extract_email(raw_email) if raw_email else ''
        vehicle_id = body.get('vehicleId',     '')
        driver     = body.get('driver',        '')
        city       = body.get('departureCity', '')
        cargo      = body.get('cargo',         '')
        plate      = body.get('plate',         '')
        priority   = body.get('priority',      'normal')
        client     = body.get('clientName',    '')

        print(f"[INFO] Registering {vehicle_id} (plate: {plate}) — "
              f"driver: {driver}, from: {city}, cargo: {cargo}, "
              f"priority: {priority}, client: {client}, email: {email or 'none'}")

        # ── SNS subscription ──────────────────────────────────────────────────
        email_sent = False
        if email and '@' in email:
            try:
                # Subscribe the client's email to the SNS topic.
                # AWS automatically sends a "Confirm subscription" email.
                # Only CONFIRMED subscribers receive future sns.publish() calls.
                sns.subscribe(
                    TopicArn=SNS_TOPIC,
                    Protocol='email',
                    Endpoint=email
                )
                email_sent = True
                print(f"[SNS] Subscription request sent to {email}")
            except Exception as e:
                print(f"[ERROR] SNS subscribe: {e}")

        # ── Response ──────────────────────────────────────────────────────────
        message = (f'Vehicle {vehicle_id} registered. '
                   + (f'Email sent to {email}' if email_sent else 'No email.'))

        return {
            'statusCode': 200,
            'headers':    CORS_HEADERS,
            'body':       json.dumps({
                'success':   True,
                'emailSent': email_sent,
                'email':     email,
                'message':   message
            })
        }

    except Exception as e:
        print(f"[ERROR] FleetRegisterVehicle: {e}")
        return {
            'statusCode': 500,
            'headers':    CORS_HEADERS,
            'body':       json.dumps({'success': False, 'error': str(e)})
        }

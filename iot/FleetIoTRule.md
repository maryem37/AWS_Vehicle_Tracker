# FleetIoTRule — AWS IoT Core Rule
# ==================================
# This file documents the IoT Core rule used in FleetPro.
# To recreate it via AWS CLI, run the command below.
#
# Rule name:    FleetIoTRule
# MQTT topic:   fleet/location
# SQL version:  2016-03-23
#
# Data flow:
#   GPS Simulator → MQTT publish("fleet/location", payload)
#                 → IoT Rule (SELECT * FROM 'fleet/location')
#                 → Lambda: FleetLocationSave
#                 → DynamoDB (FleetPositions) + Lambda (FleetLocationSendToClient)
#                 → WebSocket broadcast + SNS arrival alert
#
# ── Recreate with AWS CLI ────────────────────────────────────────────────────
#
# 1. Create the rule:
#
# aws iot create-topic-rule \
#   --rule-name FleetIoTRule \
#   --topic-rule-payload '{
#     "sql": "SELECT * FROM '"'"'fleet/location'"'"'",
#     "awsIotSqlVersion": "2016-03-23",
#     "ruleDisabled": false,
#     "actions": [
#       {
#         "lambda": {
#           "functionArn": "arn:aws:lambda:us-east-1:YOUR_ACCOUNT_ID:function:FleetLocationSave"
#         }
#       }
#     ]
#   }' \
#   --region us-east-1
#
# 2. Grant IoT Core permission to invoke the Lambda:
#
# aws lambda add-permission \
#   --function-name FleetLocationSave \
#   --statement-id iot-invoke \
#   --action lambda:InvokeFunction \
#   --principal iot.amazonaws.com \
#   --source-arn arn:aws:iot:us-east-1:YOUR_ACCOUNT_ID:rule/FleetIoTRule \
#   --region us-east-1
#
# ── Expected MQTT payload published by simulators ────────────────────────────
#
# Topic: fleet/location
# {
#   "deviceId":  "truck-001",
#   "latitude":  36.1234,
#   "longitude": 10.5678,
#   "timestamp": "2026-04-28T21:13:10Z"
# }

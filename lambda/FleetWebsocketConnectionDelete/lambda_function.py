"""
FleetWebsocketConnectionDelete — Lambda Function
=================================================
Triggered by: API Gateway WebSocket — $disconnect route
Purpose:
  When a browser tab closes or the WebSocket drops, API Gateway fires
  the $disconnect route. This function removes the ConnectionId from
  DynamoDB so we stop attempting to send GPS updates to a dead socket.

DynamoDB Table: WebSocketConnections
  - Partition key: ConnectionId (String)
"""

import boto3

dynamodb = boto3.client('dynamodb')


def lambda_handler(event, context):
    """
    API Gateway WebSocket $disconnect event shape:
    {
        "requestContext": {
            "connectionId": "abc123==",
            "routeKey":     "$disconnect",
            ...
        }
    }
    """
    try:
        connection_id = event['requestContext']['connectionId']

        # Remove the connection — no error if it doesn't exist (idempotent)
        dynamodb.delete_item(
            TableName='WebSocketConnections',
            Key={'ConnectionId': {'S': connection_id}}
        )
        print(f"[OK] Connection deleted: {connection_id}")

        return {'statusCode': 200, 'body': 'Disconnected'}

    except Exception as e:
        print(f"[ERROR] FleetWebsocketConnectionDelete: {e}")
        return {'statusCode': 500, 'body': str(e)}

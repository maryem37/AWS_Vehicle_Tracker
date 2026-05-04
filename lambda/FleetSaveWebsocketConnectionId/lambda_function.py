"""
FleetSaveWebsocketConnectionId — Lambda Function
=================================================
Triggered by: API Gateway WebSocket — $connect route
Purpose:
  When a browser opens a WebSocket connection to FleetWebSocketAPI,
  API Gateway generates a unique ConnectionId and calls this function.
  We store that ConnectionId in DynamoDB so that FleetLocationSendToClient
  can later broadcast GPS updates to every active browser tab.

DynamoDB Table: WebSocketConnections
  - Partition key: ConnectionId (String)
  - No TTL set (stale connections are purged by FleetLocationSendToClient
    when it catches a GoneException)
"""

import boto3

# Low-level DynamoDB client — straightforward put_item is enough here
dynamodb = boto3.client('dynamodb')


def lambda_handler(event, context):
    """
    API Gateway WebSocket $connect event shape:
    {
        "requestContext": {
            "connectionId": "abc123==",
            "routeKey":     "$connect",
            ...
        }
    }
    """
    try:
        connection_id = event['requestContext']['connectionId']

        # Persist the new connection so broadcast function can reach this client
        dynamodb.put_item(
            TableName='WebSocketConnections',
            Item={'ConnectionId': {'S': connection_id}}
        )
        print(f"[OK] Connection stored: {connection_id}")

        # WebSocket $connect MUST return 200 or the connection is rejected
        return {'statusCode': 200, 'body': 'Connected'}

    except Exception as e:
        print(f"[ERROR] FleetSaveWebsocketConnectionId: {e}")
        # Returning 500 causes API Gateway to reject the WebSocket upgrade
        return {'statusCode': 500, 'body': str(e)}

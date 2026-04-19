"""
Gestion des sessions via DynamoDB.
Actuellement non utilisé — l'app gère les sessions via query param JWT Cognito.
Conservé comme implémentation de référence.
"""
import boto3
import uuid
import os
import time
from botocore.exceptions import ClientError

dynamodb       = boto3.resource("dynamodb")
sessions_table = dynamodb.Table("sessions")


def create_session(username: str, ttl_seconds: int = 7 * 24 * 3600) -> str | None:
    token      = uuid.uuid4().hex + os.urandom(16).hex()
    expires_at = int(time.time()) + ttl_seconds
    try:
        sessions_table.put_item(Item={
            "session_id": token,
            "username":   username,
            "expires_at": expires_at,
        })
        return token
    except ClientError as e:
        print("DynamoDB error:", e)
        return None


def delete_session(token: str) -> bool:
    try:
        sessions_table.delete_item(Key={"session_id": token})
        return True
    except ClientError as e:
        print("DynamoDB error:", e)
        return False


def get_user_by_session(token: str) -> str | None:
    try:
        resp = sessions_table.get_item(Key={"session_id": token})
        item = resp.get("Item")
        if not item:
            return None
        if item["expires_at"] < time.time():
            delete_session(token)
            return None
        return item["username"]
    except ClientError as e:
        print("DynamoDB error:", e)
        return None

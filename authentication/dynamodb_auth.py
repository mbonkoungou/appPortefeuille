"""
Authentification via DynamoDB (bcrypt + table users).
Actuellement non utilisé — l'app utilise Cognito OAuth.
Conservé comme implémentation de référence.
"""
import boto3
from botocore.exceptions import ClientError
import bcrypt

dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table("users")


def hash_password(password: str) -> str:
    salt   = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(password: str, stored_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), stored_hash.encode("utf-8"))


def add_user(username: str, password: str, email: str = None, role: str = "user"):
    try:
        res = table.get_item(Key={"username": username})
        if "Item" in res:
            return False, "User already exists"

        user_item = {
            "username":      username,
            "password_hash": hash_password(password),
            "role":          role,
        }
        if email:
            user_item["email"] = email

        table.put_item(Item=user_item)
        return True, "User successfully created"
    except ClientError as e:
        return False, f"Error: {str(e)}"


def get_user(username: str):
    try:
        res = table.get_item(Key={"username": username})
        return res.get("Item")
    except ClientError:
        return None


def get_role(username: str):
    user = get_user(username)
    return user.get("role") if user else None


def authenticate(username: str, password: str):
    """Retourne (True, role) si auth OK, sinon (False, None)."""
    user = get_user(username)
    if not user:
        return False, None
    if verify_password(password, user["password_hash"]):
        return True, user.get("role")
    return False, None

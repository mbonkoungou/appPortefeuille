"""
CRUD formulaires d'investissement — stockés en JSON sur S3.
"""
import uuid
from datetime import datetime

from .aws_s3 import get_json_s3, get_object_metadata_s3, list_objects_s3, put_json_form_s3
from .common import FORM_PREFIX


def generate_form_key(ticker: str) -> str:
    date_str = datetime.now().strftime("%Y-%m-%d")
    uid = str(uuid.uuid4())[:8]
    return f"{FORM_PREFIX}/{date_str}_{ticker}_{uid}.json"


def save_form(ticker: str, data: dict, key: str | None = None) -> str:
    if key is None:
        key = generate_form_key(ticker)

    metadata = {
        "ticker": ticker,
        "name": data.get("societe", {}).get("nom", ""),
        "analyste": data.get("analyste", ""),
        "date": data.get("date", ""),
        "type": data.get("transaction", {}).get("type", ""),
    }

    put_json_form_s3(key, data, metadata)
    return key


def list_forms() -> list[dict]:
    objects = list_objects_s3(FORM_PREFIX + "/")
    results = []

    for obj in objects:
        key = obj["Key"]
        if key.endswith("/"):
            continue

        meta = get_object_metadata_s3(key)
        results.append({
            "key": key,
            "ticker": meta.get("ticker", ""),
            "name": meta.get("name", ""),
            "analyste": meta.get("analyste", ""),
            "date": meta.get("date", ""),
            "type": meta.get("type", ""),
            "last_modified": obj["LastModified"],
        })

    return results


def load_form(key: str) -> dict:
    return get_json_s3(key)

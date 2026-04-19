import boto3
import json
import time
from io import StringIO, BytesIO

import streamlit as st
import pandas as pd
from botocore.config import Config
from botocore.exceptions import ClientError

BUCKET = "outilquant-bucket"


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------

def get_s3_client():
    return boto3.client(
        "s3",
        aws_access_key_id=st.secrets["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=st.secrets["AWS_SECRET_ACCESS_KEY"],
        region_name=st.secrets["AWS_DEFAULT_REGION"],
        config=Config(signature_version="s3v4"),
    )


# ---------------------------------------------------------------------------
# Primitives lecture / écriture
# ---------------------------------------------------------------------------

def read_json_s3(key: str) -> str:
    s3  = get_s3_client()
    obj = s3.get_object(Bucket=BUCKET, Key=key)
    return obj["Body"].read().decode("utf-8")


def get_json_s3(key: str) -> dict:
    return json.loads(read_json_s3(key))


def read_parquet_s3(key: str, columns=None) -> pd.DataFrame:
    s3     = get_s3_client()
    obj    = s3.get_object(Bucket=BUCKET, Key=key)
    buffer = BytesIO(obj["Body"].read())
    return pd.read_parquet(buffer, columns=columns)


def write_parquet_s3(key: str, df: pd.DataFrame) -> None:
    s3     = get_s3_client()
    buffer = BytesIO()
    df.to_parquet(buffer, index=True)
    buffer.seek(0)
    s3.put_object(Bucket=BUCKET, Key=key, Body=buffer.getvalue())


def read_csv_s3(key: str) -> pd.DataFrame:
    s3   = get_s3_client()
    obj  = s3.get_object(Bucket=BUCKET, Key=key)
    data = obj["Body"].read().decode("utf-8")
    df   = pd.read_csv(StringIO(data))
    if "Date" in df.columns:
        try:
            df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
            df = df.set_index("Date").sort_index()
        except Exception:
            pass
    return df


def write_string_s3(key: str, data: bytes) -> None:
    get_s3_client().put_object(Bucket=BUCKET, Key=key, Body=data)


def list_objects_s3(prefix: str) -> list[dict]:
    s3       = get_s3_client()
    response = s3.list_objects_v2(Bucket=BUCKET, Prefix=prefix)
    return response.get("Contents", [])


def get_object_metadata_s3(key: str) -> dict:
    s3   = get_s3_client()
    head = s3.head_object(Bucket=BUCKET, Key=key)
    return head.get("Metadata", {})


def put_json_form_s3(key: str, data: dict, metadata: dict | None = None) -> None:
    s3 = get_s3_client()
    formatted_metadata = (
        {k.lower(): str(v) for k, v in metadata.items()} if metadata else {}
    )
    s3.put_object(
        Bucket=BUCKET,
        Key=key,
        Body=json.dumps(data).encode("utf-8"),
        ContentType="application/json",
        Metadata=formatted_metadata,
    )


def s3_object_exists(key: str) -> bool:
    s3 = get_s3_client()
    try:
        s3.head_object(Bucket=BUCKET, Key=key)
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "404":
            return False
        raise


# ---------------------------------------------------------------------------
# URLs signées
# ---------------------------------------------------------------------------

def generate_presigned_url(key: str, ttl: int = 3600) -> str:
    """URL signée générique pour n'importe quelle clé S3."""
    s3 = get_s3_client()
    return s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": BUCKET, "Key": key},
        ExpiresIn=ttl,
    )


def generate_presigned_url_safe(ticker: str, ttl: int = 300) -> str:
    """URL signée pour le PDF de justification (chemin conventionnel)."""
    key = f"documents_justificatifs/justification_{ticker}.pdf"
    return generate_presigned_url(key, ttl)


# ---------------------------------------------------------------------------
# PDF — upload + URL
# ---------------------------------------------------------------------------

PDF_PREFIX = "formulaires_transaction"


def upload_pdf_s3(pdf_buf: BytesIO, ticker: str) -> str:
    """Upload un PDF en mémoire et retourne la clé S3."""
    s3  = get_s3_client()
    key = f"{PDF_PREFIX}/{ticker}_{int(time.time())}.pdf"
    s3.put_object(
        Bucket=BUCKET,
        Key=key,
        Body=pdf_buf.getvalue(),
        ContentType="application/pdf",
    )
    return key


def get_pdf_presigned_url(key: str, ttl: int = 3600) -> str:
    return generate_presigned_url(key, ttl)


# ---------------------------------------------------------------------------
# Formulaires JSON — suppression
# ---------------------------------------------------------------------------

def delete_object_s3(key: str) -> None:
    """Supprime n'importe quel objet S3 par sa clé."""
    get_s3_client().delete_object(Bucket=BUCKET, Key=key)

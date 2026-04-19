import json
import requests
from typing import Any
from datamanager.aws_s3 import *
import streamlit as st

BASE_URL = "https://financialmodelingprep.com/api/v3"


class FMPLoader:
    def __init__(self):
        self.api_key = st.secrets["FMP_API_KEY"]
        self.bucket = "outilquant-bucket"
        self.base_s3_path = "fmp_dossiers"
        print("[INIT] FMPLoader initialisé")


    def _get(self, endpoint: str) -> list | dict:
        url = f"{BASE_URL}/{endpoint}?apikey={self.api_key}"
        print(f"[HTTP] GET {url}")

        resp = requests.get(url, timeout=10)
        print(f"[HTTP] Status code: {resp.status_code}")

        resp.raise_for_status()
        data = resp.json()
        print(f"[HTTP] Response type: {type(data)}")

        return data


    def _normalize_ticker(self, ticker: str) -> list[str]:
        ticker = ticker.upper()
        variants = [ticker]

        if "-" in ticker:
            variants.append(ticker.replace("-", "."))

        print(f"[TICKER] Normalized variants for '{ticker}': {variants}")
        return variants

    def _ensure_list(self, data: Any) -> list[dict]:
        if isinstance(data, list):
            print(f"[DATA] List with {len(data)} elements")
            return data
        print(f"[DATA] Not a list ({type(data)}), returning empty list")
        return []

    def _s3_key(self, ticker: str) -> str:
        key = f"{self.base_s3_path}/{ticker}.json"
        print(f"[S3] Key = {key}")
        return key

    def _try(self, name: str, fn):
        try:
            print(f"[TRY] {name}")
            return fn()
        except Exception as e:
            print(f"[SKIP] {name} failed: {e}")
            return None


    def get_company_profile(self, ticker: str) -> dict:
        data = self._get(f"profile/{ticker}")
        if isinstance(data, list) and data:
            print(f"[PROFILE] Found for {ticker}")
            return data[0]
        return {}

    def get_earnings_transcripts(self, ticker: str) -> list[dict]:
        data = self._get(f"earning_call_transcript/{ticker}")
        return self._ensure_list(data)

    def get_sec_filings(self, ticker: str) -> list[dict]:
        data = self._get(f"sec_filings/{ticker}")
        return self._ensure_list(data)


    def get_llm_payload(self, ticker: str) -> dict:
        print(f"[LLM] Building payload for '{ticker}'")

        ticker = ticker.upper()
        s3_key = self._s3_key(ticker)

        if s3_object_exists(self.bucket, s3_key):
            print(f"[S3] Cache hit for '{ticker}'")
            cached = read_json_s3(self.bucket, s3_key)
            return json.loads(cached)

        print(f"[S3] Cache miss for '{ticker}'")

        profile = self._try(
            "profile",
            lambda: self.get_company_profile(ticker)
        )

        earnings = self._try(
            "earnings_call_transcript",
            lambda: self.get_earnings_transcripts(ticker)
        )

        sec_filings = self._try(
            "sec_filings",
            lambda: self.get_sec_filings(ticker)
        )

        supported = any([
            profile,
            earnings,
            sec_filings,
        ])

        payload = {
            "ticker": ticker,
            "supported": supported,
            "profile": profile or {},
            "earnings": earnings or [],
            "sec_filings": sec_filings or [],
        }

        if supported:
            print(f"[S3] Writing payload for '{ticker}'")
            write_string_s3(
                self.bucket,
                s3_key,
                json.dumps(payload, indent=2),
            )
        else:
            print(f"[LLM] No endpoint succeeded for '{ticker}'")

        return payload


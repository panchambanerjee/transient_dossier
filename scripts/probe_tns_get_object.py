#!/usr/bin/env python3
"""Throwaway probe: TNS /api/get/object classification fields for one SN.

Reads credentials from .env. Prints key names and classification-related
fields (with timestamps) only. Never prints the API key or tns_marker.
Does not write response files.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
TNS_GET_OBJECT_URL = "https://www.wis-tns.org/api/get/object"
# Recently classified SN from the local public-objects warehouse (as of 2026-12-08).
DEFAULT_OBJNAME = "2026akvr"

# Classification-related keys on the get/object payload (and nested entries).
CLASSIFICATION_KEYS = {
    "objid",
    "objname",
    "name_prefix",
    "name",
    "object_type",
    "type",
    "typeid",
    "typename",
    "redshift",
    "redshift_err",
    "host_redshift",
    "classification",
    "classifications",
    "class_ads_bibcodes",
    "discovery_ads_bibcode",
    "discoverer",
    "discoverer_internal_name",
    "discoverydate",
    "discoverymag",
    "discmagfilter",
    "discovery_data_source",
    "reporting_group",
    "reporter",
    "reporterid",
    "source",
    "source_group",
    "source_group_name",
    "source_groupid",
    "public",
    "end_prop_period",
    "spectra",
    "obsdate",
    "jd",
    "creationdate",
    "lastmodified",
    "time_received",
}


def _load_creds() -> tuple[int, str, str]:
    load_dotenv(REPO_ROOT / ".env")
    bot_id = os.environ.get("TNS_BOT_ID", "").strip()
    bot_name = os.environ.get("TNS_BOT_NAME", "").strip()
    api_key = os.environ.get("TNS_API_KEY", "").strip()
    missing = [
        n
        for n, v in (
            ("TNS_BOT_ID", bot_id),
            ("TNS_BOT_NAME", bot_name),
            ("TNS_API_KEY", api_key),
        )
        if not v
    ]
    if missing:
        raise SystemExit(f"Missing credentials in .env: {', '.join(missing)}")
    return int(bot_id), bot_name, api_key


def _marker(bot_id: int, bot_name: str) -> str:
    return f'tns_marker{{"tns_id":{bot_id},"type":"bot","name":"{bot_name}"}}'


def _is_timestampish(key: str, value: Any) -> bool:
    if value is None:
        return False
    key_l = key.lower()
    return any(
        tok in key_l for tok in ("date", "time", "modified", "received", "period", "jd")
    )


def _print_classification_fields(obj: Any, prefix: str = "") -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            path = f"{prefix}.{key}" if prefix else key
            interesting = key in CLASSIFICATION_KEYS or _is_timestampish(key, value)
            if not interesting:
                if isinstance(value, (dict, list)):
                    _print_classification_fields(value, path)
                continue
            if isinstance(value, dict):
                print(f"{path}: <dict keys={sorted(value.keys())}>")
                _print_classification_fields(value, path)
            elif isinstance(value, list):
                print(f"{path}: <list len={len(value)}>")
                _print_classification_fields(value, path)
            else:
                print(f"{path}: {value!r}")
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            _print_classification_fields(item, f"{prefix}[{i}]")


def main() -> int:
    objname = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OBJNAME
    bot_id, bot_name, api_key = _load_creds()
    # Build marker for the request only; never print it or the api_key.
    headers = {"User-Agent": _marker(bot_id, bot_name)}
    form = {
        "api_key": api_key,
        "data": json.dumps({"objname": objname, "spectra": "1"}),
    }

    print(f"endpoint: {TNS_GET_OBJECT_URL}")
    print(f"objname: {objname}")
    print("(credentials loaded; api_key and tns_marker not printed)")
    print()

    with httpx.Client(timeout=60.0, trust_env=True) as client:
        response = client.post(TNS_GET_OBJECT_URL, headers=headers, data=form)

    print(f"http_status: {response.status_code}")
    try:
        payload = response.json()
    except json.JSONDecodeError:
        print("body: <non-JSON>")
        return 1

    print("top_level_keys:", sorted(payload.keys()))
    print("id_code:", payload.get("id_code"))
    print("id_message:", payload.get("id_message"))

    data = payload.get("data")
    # TNS get/object returns the object dict directly under data (not data.reply).
    if not isinstance(data, dict):
        print("data: <missing or unexpected shape>")
        return 1

    print("data_keys:", sorted(data.keys()))
    print()
    print("--- classification-related fields (incl. timestamps) ---")
    _print_classification_fields(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Environment-backed configuration."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field


class TnsCredentials(BaseModel):
    """TNS bot credentials used for staged CSV downloads."""

    bot_id: int = Field(description="TNS bot id for the tns_marker user-agent")
    bot_name: str = Field(description="TNS bot name for the tns_marker user-agent")
    api_key: str = Field(description="TNS API key submitted with download requests")


def load_tns_credentials(*, env_file: Path | None = None) -> TnsCredentials:
    """Load TNS_* credentials from the environment, optionally via a .env file."""
    if env_file is not None:
        load_dotenv(env_file)
    else:
        load_dotenv()

    bot_id_raw = os.environ.get("TNS_BOT_ID", "").strip()
    bot_name = os.environ.get("TNS_BOT_NAME", "").strip()
    api_key = os.environ.get("TNS_API_KEY", "").strip()
    missing = [
        name
        for name, value in (
            ("TNS_BOT_ID", bot_id_raw),
            ("TNS_BOT_NAME", bot_name),
            ("TNS_API_KEY", api_key),
        )
        if not value
    ]
    if missing:
        raise ValueError(
            "Missing required TNS credentials: " + ", ".join(missing)
        )
    return TnsCredentials(
        bot_id=int(bot_id_raw),
        bot_name=bot_name,
        api_key=api_key,
    )


def tns_marker(credentials: TnsCredentials) -> str:
    """Build the tns_marker User-Agent string for bot downloads."""
    return (
        'tns_marker{"tns_id":'
        f"{credentials.bot_id}"
        ',"type":"bot","name":'
        f'"{credentials.bot_name}"}}'
    )

"""Normalized light-curve point model."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class LightCurvePoint(BaseModel):
    """One photometric measurement in a common survey-agnostic shape."""

    object_id: str
    survey: Literal["ztf", "lsst"]
    band: str
    mjd_utc: float = Field(description="Observation midpoint MJD on the UTC scale")
    flux: float = Field(description="Flux in nanojansky (nJy)")
    flux_err: float = Field(description="Flux uncertainty in nanojansky (nJy)")
    kind: Literal["detection", "non-detection", "forced"]
    available_at: datetime | None = Field(
        default=None,
        description=(
            "UTC time when this point became available from the source. "
            "None when the source provides no release/publish timestamp."
        ),
    )

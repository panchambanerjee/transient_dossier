"""Normalized light-curve point model."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator


class LightCurvePoint(BaseModel):
    """One photometric measurement in a common survey-agnostic shape.

    ``flux`` / ``flux_err`` are difference-image flux in nanojansky (nJy) for
    both ZTF and Rubin: flux relative to the reference/template image, not
    total source flux. Negative values are valid (e.g. ZTF ``isdiffpos`` < 0,
    or negative Rubin ``psfFlux``).

    For ``kind="non-detection"``, ``flux`` and ``flux_err`` must be ``None`` and
    ``upper_limit_flux_njy`` holds the limiting flux. For other kinds,
    ``flux`` / ``flux_err`` are required and ``upper_limit_flux_njy`` is
    ``None``.
    """

    object_id: str
    survey: Literal["ztf", "lsst"]
    band: str
    mjd_utc: float = Field(description="Observation midpoint MJD on the UTC scale")
    flux: float | None = Field(
        default=None,
        description=(
            "Difference-image flux in nanojansky (nJy); None for non-detections"
        ),
    )
    flux_err: float | None = Field(
        default=None,
        description=(
            "Difference-image flux uncertainty in nJy; None for non-detections"
        ),
    )
    upper_limit_flux_njy: float | None = Field(
        default=None,
        description=(
            "Positive upper-limit flux in nJy for non-detections; None otherwise"
        ),
    )
    kind: Literal["detection", "non-detection", "forced"]
    available_at: datetime | None = Field(
        default=None,
        description=(
            "UTC time when this point became available from the source. "
            "None when the source provides no release/publish timestamp."
        ),
    )

    @model_validator(mode="after")
    def validate_flux_fields_for_kind(self) -> Self:
        if self.kind == "non-detection":
            if self.flux is not None or self.flux_err is not None:
                raise ValueError(
                    "non-detection points must not set flux or flux_err; "
                    "use upper_limit_flux_njy"
                )
            if self.upper_limit_flux_njy is None:
                raise ValueError(
                    "non-detection points require upper_limit_flux_njy"
                )
        else:
            if self.flux is None or self.flux_err is None:
                raise ValueError(
                    f"{self.kind} points require flux and flux_err"
                )
            if self.upper_limit_flux_njy is not None:
                raise ValueError(
                    f"{self.kind} points must not set upper_limit_flux_njy"
                )
        return self

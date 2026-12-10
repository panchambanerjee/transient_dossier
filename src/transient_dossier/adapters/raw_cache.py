"""Immutable raw response cache under data/raw/."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def write_raw_json(
    path: Path,
    payload: Any,
    *,
    url: str,
    http_status: int,
    fetched_at: datetime | None = None,
    extra_meta: dict[str, Any] | None = None,
) -> tuple[Path, str, datetime]:
    """Write JSON bytes unchanged once; companion .fetch.json records fetch time."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()
    fetched = fetched_at or datetime.now(timezone.utc)

    if path.exists():
        existing = path.read_bytes()
        if existing != data:
            raise FileExistsError(
                "Refusing to overwrite existing raw file with different bytes: "
                f"{path}"
            )
    else:
        path.write_bytes(data)

    sidecar = {
        "fetched_at": fetched.astimezone(timezone.utc).isoformat(),
        "url": url,
        "sha256": digest,
        "http_status": http_status,
    }
    if extra_meta:
        sidecar.update(extra_meta)
    sidecar_path = Path(str(path) + ".fetch.json")
    if not sidecar_path.exists():
        sidecar_path.write_text(json.dumps(sidecar, indent=2) + "\n", encoding="utf-8")
    return path, digest, fetched.replace(tzinfo=None)


def read_raw_json(path: Path) -> Any:
    """Load a cached JSON payload."""
    return json.loads(path.read_text(encoding="utf-8"))

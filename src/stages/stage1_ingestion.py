"""Stage 1: read source snapshots with retries and land them unchanged in Bronze."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

MAX_READ_ATTEMPTS = 3


def read_with_retry(
    path: Path,
    log: Callable[[str, str, dict[str, Any]], None],
    attempts: int = MAX_READ_ATTEMPTS,
) -> str:
    """Retry transient I/O errors; log each retry and the final failure."""
    for attempt in range(1, attempts + 1):
        try:
            return path.read_text(encoding="utf-8")
        except OSError as exc:
            details = {"source": path.name, "attempt": attempt,
                       "error_type": type(exc).__name__, "message": str(exc)}
            if attempt == attempts:
                log("ingestion", "failed", details)
                raise
            log("ingestion", "retry", details)
    raise AssertionError("unreachable")


def ingest(
    dataset_path: Path,
    catalogue_path: Path,
    bronze_dir: Path,
    log: Callable[[str, str, dict[str, Any]], None],
) -> dict[str, Any]:
    """Land the employee dataset and the learning catalogue in Bronze, untouched."""
    bronze_dir.mkdir(parents=True, exist_ok=True)
    landed = {}
    for name, path in (("records", dataset_path), ("catalogue", catalogue_path)):
        text = read_with_retry(path, log)
        try:
            landed[name] = json.loads(text)
        except json.JSONDecodeError as exc:
            log("ingestion", "failed", {"source": path.name, "error_type": type(exc).__name__,
                                        "message": str(exc)})
            raise
        (bronze_dir / f"bronze_{name}.json").write_text(text, encoding="utf-8")
    return landed

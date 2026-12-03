"""Stable, opt-in anomaly selection."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Any


def selected(config: Any, seed: int, category: str, key: str) -> bool:
    if category not in config.enabled:
        return False
    rate = config.rates[category]
    digest = hashlib.sha256(f"{seed}:{category}:{key}".encode("utf-8")).digest()
    value = int.from_bytes(digest[:8], "big") / 2**64
    return Decimal(str(value)) < rate


def describe(category: str, entity: str, source_id: int, detail: str) -> dict[str, Any]:
    return {
        "category": category,
        "entity": entity,
        "source_id": source_id,
        "detail": detail,
    }

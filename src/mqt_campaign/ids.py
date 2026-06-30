"""Stable identifiers and deterministic seed derivation."""

from __future__ import annotations

import hashlib
from typing import Mapping


def stable_hash(*parts: object, length: int = 16) -> str:
    payload = "|".join(str(part) for part in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:length]


def make_run_id(task: Mapping[str, object], length: int = 16) -> str:
    return stable_hash(
        task["campaign_id"],
        task["algorithm"],
        task["circuit_size"],
        task["backend_name"],
        task["shots"],
        task["user_seed"],
        task["optimization_level"],
        length=length,
    )


def derive_seed(user_seed: int, run_id: str, purpose: str) -> int:
    digest = hashlib.sha256(f"{user_seed}|{run_id}|{purpose}".encode("utf-8")).hexdigest()
    # Qiskit seed parameters expect standard Python integers; 32-bit is portable.
    return int(digest[:8], 16)

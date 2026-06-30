"""Process environment helpers."""

from __future__ import annotations

import os


def configure_thread_environment(threads: int = 1) -> None:
    """Avoid CPU oversubscription before starting worker processes."""
    value = str(max(1, int(threads)))
    os.environ.setdefault("OMP_NUM_THREADS", value)
    os.environ.setdefault("MKL_NUM_THREADS", value)
    os.environ.setdefault("OPENBLAS_NUM_THREADS", value)
    os.environ.setdefault("NUMEXPR_NUM_THREADS", value)

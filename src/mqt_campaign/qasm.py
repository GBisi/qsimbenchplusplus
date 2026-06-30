"""OpenQASM export helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any


class QasmExportError(RuntimeError):
    pass


def export_openqasm(circuit: Any, path: Path) -> dict[str, str | None]:
    """Export OpenQASM, preferring OpenQASM 3 and falling back to OpenQASM 2."""
    path.parent.mkdir(parents=True, exist_ok=True)
    qasm3_error: Exception | None = None

    try:
        from qiskit import qasm3

        path.write_text(qasm3.dumps(circuit), encoding="utf-8")
        return {"path": str(path), "version": "3", "fallback_reason": None}
    except Exception as exc:
        qasm3_error = exc

    try:
        from qiskit import qasm2

        path.write_text(qasm2.dumps(circuit), encoding="utf-8")
        return {
            "path": str(path),
            "version": "2",
            "fallback_reason": f"OpenQASM 3 export failed: {qasm3_error}",
        }
    except Exception:
        pass

    try:
        path.write_text(circuit.qasm(), encoding="utf-8")
        return {
            "path": str(path),
            "version": "2-legacy",
            "fallback_reason": f"OpenQASM 3 export failed: {qasm3_error}",
        }
    except Exception as exc:
        raise QasmExportError(
            f"Could not export circuit to OpenQASM. qasm3_error={qasm3_error}; final_error={exc}"
        ) from exc
